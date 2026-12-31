///|
fn expected_event(data : Bytes) -> @stream.Observation {
  {
    code: "OK",
    value: "",
    events: if data.find(b"X") is Some(_) {
      ["X"]
    } else {
      []
    },
  }
}

///|
fn loses_marker(_data : Bytes, _cuts : Array[Int32]) -> @stream.Observation {
  { code: "OK", value: "", events: [], }
}

///|
test "a shared semantic error is invisible to partition equivalence" {
  let data = b"abcXdef"
  let old = @stream.check(data, loses_marker)
  assert_true(old.exhaustive && old.checked == 63)
  assert_true(expected_event(data) != loses_marker(data, []))
  assert_eq(old.status, "PASS")
  let spec = @stream.Reference::new("marker/1", expected_event, domain=_ => true)
  let r = spec.compare(data, loses_marker, cuts=[2, 3, 4])
  assert_true(r.status == "FAIL" && r.data == b"X" && r.cuts == [])
  let raw = r.to_json().stringify()
  assert_eq(spec.verify(raw, loses_marker).status, "FAIL")
  assert_eq(spec.verify(raw, (b, _) => expected_event(b)).status, "PASS")
}

///|
test "model ID, record type and deletion proof are checked before any callback" {
  let mut called = 0
  let counted = fn(data) {
    called += 1
    expected_event(data)
  }
  let spec = @stream.Reference::new("marker/1", counted)
  let other = @stream.Reference::new("marker/2", counted)
  let item = spec.compare(b"aX", loses_marker, cuts=[1])
  assert_true(item.data == b"aX" && item.cuts == [])
  let raw = item.to_json().stringify()
  called = 0
  let blocked = try {
    ignore(other.start_verify(raw))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(blocked)
  let legacy = try {
    ignore(@stream.start_verify(raw))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(legacy)
  let forged : Array[@stream.Comparison] = [
    { ..item, data: b"Xa", },
    { ..item, cuts: [2], },
    { ..item, original_cuts: [], cuts: [1], },
    { ..item, original_cuts: [1, 1], },
    { ..item, status: "PASS", },
  ]
  for invalid in forged {
    let refused = try {
      ignore(spec.start_verify(invalid.to_json().stringify()))
      false
    } catch {
      @stream.Invalid(_) => true
      _ => false
    }
    assert_true(refused)
  }
  assert_eq(called, 0)
  for name in ["", "has space", "m\n1", "中文"] {
    let refused = try {
      ignore(@stream.Reference::new(name, counted))
      false
    } catch {
      @stream.Invalid(_) => true
      _ => false
    }
    assert_true(refused)
  }
}

///|
test "an empty payload can be a real failure and can round-trip" {
  let spec = @stream.Reference::new(
    "example/empty1",
    _ => { code: "EMPTY", value: "", events: [], },
    domain=_ => true,
  )
  let r = spec.compare(b"abc", loses_marker, cuts=[1, 2])
  assert_true(
    r.status == "FAIL" && r.data == b"" && r.cuts == [] && !r.budget_hit,
  )
  let raw = r.to_json().stringify()
  let partial = spec.verify(raw, (b, c) => {
    if b.is_empty() {
      { code: "EMPTY", value: "", events: [], }
    } else {
      loses_marker(b, c)
    }
  })
  assert_true(
    partial.status == "FAIL" &&
    partial.original is Some(_) &&
    partial.reduced is None,
  )
  let changed = spec.verify(raw, (_, _) => {
    code: "DIFFERENT",
    value: "",
    events: [],
  })
  assert_eq(changed.status, "CHANGED")
  let tiny = spec.compare(b"", loses_marker)
  assert_eq(
    spec.verify(tiny.to_json().stringify(), loses_marker).status,
    "FAIL",
  )
  assert_true(tiny.attempts == 0 && !tiny.budget_hit)
  let bad = try {
    ignore(spec.start_compare(b"", cuts=[1]))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(bad)
}

///|
test "domain, JSON structure, stable signature and budget" {
  let spec = @stream.Reference::new(
    "marker/1",
    expected_event,
    domain=b => b.has_prefix(b"["),
    json_mode=true,
  )
  let input = b"[0,1,\"X\",null]"
  let first = spec.compare(input, loses_marker, cuts=[1], shrink=0)
  assert_true(
    first.data == input &&
    first.cuts == [1] &&
    first.attempts == 0 &&
    first.budget_hit,
  )
  let limited = spec.compare(input, loses_marker, cuts=[1], shrink=1)
  assert_true(
    limited.data == input &&
    limited.cuts == [] &&
    limited.attempts == 1 &&
    limited.budget_hit,
  )
  let r = spec.compare(input, loses_marker, cuts=[1])
  assert_true(
    r.data == b"[\"X\"]" && r.cuts == [] && r.difference == first.difference,
  )
  let invalid = try {
    ignore(spec.start_compare(b"[X"))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(invalid)
  let different = @stream.Reference::new("marker/1", expected_event, domain=b => {
    b.length() > 5
  })
  let blocked = try {
    ignore(different.start_verify(r.to_json().stringify()))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(blocked)
}

///|
test "a split-specific fault cannot turn into another semantic error" {
  let spec = @stream.Reference::new("marker/1", expected_event, domain=_ => true)
  let observe = fn(b : Bytes, c : Array[Int32]) -> @stream.Observation {
    if b.find(b"X") is Some(_) && c.is_empty() {
      { code: "WRONG", value: "", events: [], }
    } else {
      loses_marker(b, c)
    }
  }
  let r = spec.compare(b"abcXdef", observe, cuts=[1, 2, 3, 4, 5, 6])
  assert_true(r.cuts == [1] && r.data.length() == 2)
  assert_true(r.difference is Some(d) && d.kind == "EVENT_COUNT")
  assert_eq(spec.verify(r.to_json().stringify(), observe).status, "FAIL")
}

///|
test "reference snapshots and implementation drift fail closed" {
  let shared = ["X"]
  let spec = @stream.Reference::new("stable", _ => {
    code: "OK",
    value: "",
    events: shared,
  })
  let mut reads = 0
  let late = try {
    ignore(
      spec.compare(b"abc", (b, c) => {
        reads += 1
        if reads == 2 {
          shared.clear()
        }
        loses_marker(b, c)
      }),
    )
    false
  } catch {
    @stream.Unstable => true
    _ => false
  }
  assert_true(late)
  let mutable = @stream.Reference::new("drifting", _ => {
    shared.push("X")
    { code: "OK", value: "", events: shared, }
  })
  let early = try {
    ignore(mutable.start_compare(b"abc"))
    false
  } catch {
    @stream.Unstable => true
    _ => false
  }
  assert_true(early)
  let steady = @stream.Reference::new("marker/1", expected_event)
  let mut calls = 0
  let observer = try {
    ignore(
      steady.compare(b"X", (b, c) => {
        calls += 1
        if calls <= 2 {
          loses_marker(b, c)
        } else {
          expected_event(b)
        }
      }),
    )
    false
  } catch {
    @stream.Unstable => true
    _ => false
  }
  assert_true(observer)
}

///|
test "try removing a complete delivery plan and a whole multibyte character" {
  let spec = @stream.Reference::new("pair/1", _ => {
    code: "OK",
    value: "ok",
    events: [],
  })
  let pair = spec.compare(
    b"abc",
    (_, cuts) => {
      code: "OK",
      value: if cuts.length() == 1 {
        "ok"
      } else {
        "error"
      },
      events: [],
    },
    cuts=[1, 2],
    shrink=2,
  )
  assert_eq(pair.cuts.length(), 0)
  let bytes = @stream.Reference::new(
    "unicode/1",
    _ => { code: "OK", value: "ok", events: [], },
    domain=data => {
      try {
        ignore(@utf8.decode(data))
        true
      } catch {
        _ => false
      }
    },
  )
  let empty = bytes.compare(@utf8.encode("é"), loses_marker, shrink=2)
  assert_true(empty.data.is_empty())
}

///|
test "a shorter counterexample can require keeping a different cut" {
  let spec = @stream.Reference::new(
    "ab/1",
    _ => { code: "OK", value: "", events: [], },
    domain=_ => true,
  )
  let observer = fn(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    let lost = data.find(b"AB") is Some(_) && !cuts.is_empty()
    { code: if lost { "LOST" } else { "OK" }, value: "", events: [], }
  }
  let r = spec.compare(b"ABA", observer, cuts=[1, 2], shrink=12)
  assert_true(r.data == b"AB" && r.cuts == [1])
  assert_true(r.minimal && !r.budget_hit && r.attempts <= 12)
  let under = spec.compare(b"ABA", observer, cuts=[1, 2], shrink=11)
  assert_false(under.minimal)
  assert_eq(spec.verify(r.to_json().stringify(), observer).status, "FAIL")
}

///|
test "exact budgets count distinct plans and never consume a duplicate" {
  let data = Bytes::make(126, b'a')
  let model = @stream.Reference::new(
    "at-limit/1",
    _ => { code: "OK", value: "", events: [], },
    domain=_ => true,
  )
  let read = fn(b : Bytes, c : Array[Int32]) -> @stream.Observation {
    let original = b == data && c == [63]
    { code: if original { "BAD" } else { "OK" }, value: "", events: [], }
  }
  // 127 uncut lengths + 63 * 63 nonempty pairs, minus the original.
  let all = model.compare(data, read, cuts=[63], shrink=4095)
  assert_true(all.minimal && all.attempts == 4095 && !all.budget_hit)
  assert_true(all.data == data && all.cuts == [63])
  let low = model.compare(data, read, cuts=[63], shrink=4094)
  assert_false(low.minimal)
}

///|
test "a fixed body has exactly the subsets of the original cuts" {
  let spec = @stream.Reference::new("fixed/1", _ => {
    code: "OK",
    value: "",
    events: ["marker"],
  })
  let data = Bytes::make(4096, b'a')
  let single = spec.compare(data, loses_marker, shrink=0)
  assert_true(single.minimal && single.attempts == 0 && !single.budget_hit)
  let cuts = Array::makei(12, i => i + 1)
  let result = spec.compare(data, loses_marker, cuts~, shrink=4095)
  assert_true(result.minimal && result.data == data && result.cuts == [])
  assert_eq(result.attempts, 1)
  let overflow = spec.compare(
    data,
    loses_marker,
    cuts=Array::makei(13, i => i + 1),
    shrink=4096,
  )
  assert_false(overflow.minimal)
}

///|
test "exact budget counts distinct plans without calling user code" {
  let mut calls = 0
  let spec = @stream.Reference::new(
    "bound/1",
    data => {
      calls += 1
      expected_event(data)
    },
    domain=_ => {
      calls += 1
      false
    },
  )
  assert_true(spec.exact_budget(b"ABA", cuts=[1, 2]) == Some(12))
  assert_true(spec.exact_budget(b"") == Some(0))
  let repeated = Bytes::make(4096, b'a')
  assert_true(spec.exact_budget(repeated) == Some(4096))
  assert_true(spec.exact_budget(repeated, cuts=[1]) == None)
  let fixed = @stream.Reference::new("fixed/1", expected_event)
  assert_true(fixed.exact_budget(b"ABA", cuts=[1, 2]) == Some(3))
  assert_true(fixed.exact_budget(b"abc") == Some(0))
  let bad = try {
    ignore(spec.exact_budget(b"abc", cuts=[1, 1]))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(bad)
  assert_eq(calls, 0)
}

///|
test "editing a reference replay must not erase the original failure" {
  let ok : @stream.Observation = { code: "OK", value: "", events: ["a"], }
  let oracle = @stream.Reference::new("row-delivery/v1", _ => ok)
  let reader = fn(_data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    if cuts == [1] {
      return { ..ok, events: [], }
    }
    ok
  }
  let example = oracle.compare(b"ab", reader, cuts=[1])
  assert_eq(example.status, "FAIL")
  assert_eq(example.cuts == [1], true)
  let before = oracle.verify(example.to_json().stringify(), reader)
  assert_eq(before.status, "FAIL")
  // Try a whole read locally, leaving the original failure as a regression check.
  example.cuts.clear()
  let after = oracle.verify(example.to_json().stringify(), reader)
  assert_eq(after.status, "FAIL")
  assert_eq(example.original_cuts == [1], true)
}
