///|
test "byte offsets can split a scalar and preserve the exact byte stream" {
  let b = @utf8.encode("a雪")
  let parts = @stream.chunks(b, [1, 2])
  @debug.assert_eq(parts.length(), 3)
  @debug.assert_eq(parts[0] + parts[1] + parts[2], b)
  @debug.assert_eq(parts[1].length(), 1)
  for cuts in [[0], [1, 1], [2, 1], [4], [-1]] {
    let bad = try {
      ignore(@stream.chunks(b, cuts))
      false
    } catch {
      _ => true
    }
    @debug.assert_eq(bad, true)
  }
}

///|
test "check every partition of short documents, with one whole-input control" {
  let seen : Map[String, Bool] = Map([])
  let report = @stream.check(
    b"abcd",
    (_, cuts) => {
      seen[cuts.map(x => x.to_string()).join(",")] = true
      { code: "OK", value: "same", events: [], }
    },
    limit=100,
  )
  @debug.assert_eq(report.status, "PASS")
  @debug.assert_eq(seen.length(), 8)
  @debug.assert_eq(report.checked, 7)
  @debug.assert_eq(report.covered, 3)
  @debug.assert_eq(report.exhaustive, true)
}

///|
test "preserve the mismatch category and the affected event through ddmin" {
  let target = fn(_data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    if cuts.contains(2) && cuts.contains(7) {
      { code: "ok", value: "x", events: ["A", "C"], }
    } else if cuts.contains(3) {
      { code: "different", value: "x", events: [], }
    } else {
      { code: "ok", value: "x", events: ["A", "B"], }
    }
  }
  let r = @stream.check(b"123456789", target)
  @debug.assert_eq(r.status, "FAIL")
  @debug.assert_eq(r.cuts, [2, 7])
  let diff = @stream.replay(r.data, r.cuts, target).unwrap()
  @debug.assert_eq(diff.kind, "EVENT")
  @debug.assert_eq(diff.event, 1)
  @debug.assert_eq(r.original_cuts.length(), 8)
  @debug.assert_eq(r.exhaustive, false)
}

///|
test "byte deletion rebases cuts and cannot leave the declared input language" {
  let valid = fn(b : Bytes) {
    b.length() >= 2 && b[0] == b'[' && b[b.length() - 1] == b']'
  }
  let target = fn(bytes : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    let bad = cuts.any(k => bytes[k - 1] == b'X' && bytes[k] == b'Y')
    { code: "OK", value: if bad { "corrupt" } else { "good" }, events: [], }
  }
  let r = @stream.check(b"[aXXXXYzzz]", target, domain=valid)
  @debug.assert_eq(r.status, "FAIL")
  @debug.assert_eq(r.data, b"[XY]")
  @debug.assert_eq(r.cuts, [2])
  @debug.assert_eq(r.budget_hit, false)
  @debug.assert_eq(
    @stream.replay(r.data, r.cuts, target).unwrap().kind,
    "VALUE",
  )
}

///|
test "alternating results cannot be certified as stable, even for a passing split" {
  let mut counter = 0
  let alternate = fn(_ : Bytes, _ : Array[Int32]) -> @stream.Observation {
    counter += 1
    { code: (counter % 2).to_string(), value: "", events: [], }
  }
  let unstable = try {
    ignore(@stream.replay(b"x", [], alternate))
    false
  } catch {
    @stream.Unstable => true
    _ => false
  }
  @debug.assert_eq(unstable, true)
}

///|
test "a flaky split blocks a clean exhaustive result" {
  let mut count = 0
  let r = @stream.check(b"ab", (_, cuts) => {
    if !cuts.is_empty() {
      count += 1
    }
    { code: if count > 1 { "lost" } else { "ok" }, value: "", events: [], }
  })
  @debug.assert_eq(r.status, "UNSTABLE")
  @debug.assert_eq(r.exhaustive, false)
}

///|
test "replay snapshots caller-owned cut arrays before callbacks" {
  let offsets = [1]
  let diff = @stream.replay(b"xy", offsets, (_, cuts) => {
    offsets[0] = 0
    {
      code: if cuts.contains(0) {
        "bad"
      } else {
        "ok"
      },
      value: "",
      events: [],
    }
  })
  @debug.assert_eq(diff is None, true)
}

///|
test "changing the observed value cannot replace the original defect when reducing" {
  let target = fn(_ : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    let v = match cuts.length() {
      0 => "clean"
      1 => "empty"
      _ => "corrupt"
    }
    { code: "ok", value: v, events: [], }
  }
  let r = @stream.check(b"abc", target)
  @debug.assert_eq(r.cuts, [1, 2])
}

///|
test "editing a local replay does not mutate the original schedule" {
  let r = @stream.check(
    b"abc",
    (_, cuts) => { code: cuts.length().to_string(), value: "", events: [], },
    shrink=0,
  )
  r.cuts[0] = 2
  @debug.assert_eq(r.original_cuts, [1, 2])
}

///|
test "JSON mode preserves wire escapes and can remove complete peers around the fault" {
  let data = b"{\"city\":\"Shanghai\",\"a\":\"\\u1234\",\"n\":123}"
  let target = fn(b : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    let bad = match b.find(b"\\u1234") {
      Some(start) => cuts.any(k => k >= start + 2 && k <= start + 5)
      None => false
    }
    { code: if bad { "prefix" } else { "ok" }, value: "", events: [], }
  }
  let must_keep_a = fn(b : Bytes) { b.find(b"\"a\"") is Some(_) }
  let r = @stream.check(data, target, domain=must_keep_a, json_mode=true)
  @debug.assert_eq(r.data, b"{\"a\":\"\\u1234\"}")
  @debug.assert_eq(r.cuts.length(), 1)
  for invalid in [b"{\"k\":1,\"k\":2}", b"\xff", b"{"] {
    let rejected = try {
      ignore(@stream.check(invalid, target, json_mode=true))
      false
    } catch {
      _ => true
    }
    @debug.assert_eq(rejected, true)
  }
}

///|
test "reject vacuous passes, invalid budgets and excessively large inputs" {
  let clean = fn(_ : Bytes, _ : Array[Int32]) -> @stream.Observation {
    { code: "ok", value: "", events: [], }
  }
  for bytes in [b"", b"x", Bytes::make(32769, b'x')] {
    let rejected = try {
      ignore(@stream.check(bytes, clean))
      false
    } catch {
      _ => true
    }
    @debug.assert_eq(rejected, true)
  }
  for pair in [(0, 0), (8193, 0), (1, 4097), (2, -1)] {
    let rejected = try {
      ignore(@stream.check(b"xy", clean, limit=pair.0, shrink=pair.1))
      false
    } catch {
      _ => true
    }
    @debug.assert_eq(rejected, true)
  }
}

///|
test "short partitions, repeated trials, seed order and a truncated schedule" {
  let trace = fn(seed : Int32, n : Int32) -> Array[String] raise {
    let log = []
    let r = @stream.check(
      b"abcdefgh",
      (_, cuts) => {
        log.push(cuts.map(k => k.to_string()).join(","))
        { code: "ok", value: "", events: [], }
      },
      seed~,
      limit=n,
    )
    @debug.assert_eq(r.checked, n.min(127))
    @debug.assert_eq(r.exhaustive, n >= 127)
    @debug.assert_eq(r.singles, 7)
    log
  }
  let x = trace(1, 128)
  @debug.assert_eq(x.length(), 256)
  @debug.assert_eq(x, trace(1, 128))
  @debug.assert_eq(x == trace(2, 128), false)
  ignore(trace(1, 9))
}

///|
test "truncated shrink preserves the original evidence and reports exhaustion" {
  let r = @stream.check(
    b"abcdef",
    (_, cuts) => {
      code: "ok",
      value: "",
      events: if cuts.is_empty() {
        ["x", "y"]
      } else {
        ["x"]
      },
    },
    shrink=0,
  )
  @debug.assert_eq(r.budget_hit, true)
  @debug.assert_eq(r.attempts, 0)
  @debug.assert_eq(r.difference.unwrap().kind, "EVENT_COUNT")
  @debug.assert_eq(r.difference.unwrap().expected_item, Some("y"))
  @debug.assert_eq(r.cuts, [1, 2, 3, 4, 5])
}

///|
test "a text observer sees each completed scalar once, including BOM inside a stream" {
  let x = b"\xef\xbb\xbf\xe9\x9b\xaa\xf0\x9f\x98\x80\xef\xbb\xbf"
  let parts = @stream.text_chunks(x, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
  @debug.assert_eq(parts, [
    "", "", "\uFEFF", "", "", "雪", "", "", "", "😀", "\uFEFF",
  ])
  for
    bad in [
      b"\x80", b"\xc0\xaf", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xe2\x82",
    ] {
    let cuts = Array::makei(bad.length() - 1, i => i + 1)
    let rejected = try {
      ignore(@stream.text_chunks(bad, cuts))
      false
    } catch {
      _ => true
    }
    @debug.assert_eq(rejected, true)
  }
}

///|
test "replaying a saved failure checks both the dense original and the smaller fix" {
  let run = fn(min : Int32) {
    fn(_ : Bytes, cuts : Array[Int32]) -> @stream.Observation {
      {
        code: "OK",
        value: "",
        events: if cuts.length() >= min {
          ["bad"]
        } else {
          []
        },
      }
    }
  }
  let report = @stream.check(b"abc", run(1))
  @debug.assert_eq(report.cuts.length(), 1)
  let record = report.to_json().stringify()
  let partial = @stream.verify_witness(record, run(2))
  @debug.assert_eq(partial.status, "FAIL")
  @debug.assert_eq(partial.original is Some(_), true)
  @debug.assert_eq(partial.reduced is None, true)
  @debug.assert_eq(@stream.verify_witness(record, run(3)).status, "PASS")
}

///|
test "unreachable wire edits never reach the observer" {
  let mk = fn(_ : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    { code: if cuts.is_empty() { "OK" } else { "BAD" }, value: "", events: [], }
  }
  let base = @stream.check(b"abab", mk).to_json()
  let mut invoked = 0
  let count = fn(b, c) {
    invoked += 1
    mk(b, c)
  }
  guard base is Object(fields) else { fail("report must be an object") }
  fields["originalCuts"] = [1]
  fields["bytes"] = "YWI="
  fields["cuts"] = [1]
  let ok = @stream.verify_witness(base.stringify(), mk)
  @debug.assert_eq(ok.status, "FAIL")
  fields["bytes"] = "YmE="
  let invalid = try {
    ignore(@stream.verify_witness(base.stringify(), count))
    false
  } catch {
    _ => true
  }
  @debug.assert_eq(invalid, true)
  @debug.assert_eq(invoked, 0)
}

///|
test "replay keeps the restored original, reduced and changed failure semantics distinct" {
  let observe = fn(_ : Bytes, c : Array[Int32]) -> @stream.Observation {
    { code: "ok", value: if c.is_empty() { "a" } else { "b" }, events: [], }
  }
  let text = @stream.check(b"abc", observe).to_json().stringify()
  let result = @stream.verify_witness(text, (_, c) => {
    code: "ok",
    value: if c.length() == 1 {
      "different"
    } else {
      "a"
    },
    events: [],
  })
  @debug.assert_eq(result.status, "CHANGED")
  @debug.assert_eq(result.original is None, true)
  @debug.assert_eq(result.reduced.unwrap().actual_item, Some("different"))
  let mut called = 0
  let obs = fn(b, c) {
    called += 1
    observe(b, c)
  }
  let invalid = try {
    ignore(@stream.verify_witness(text, obs, domain=_ => false))
    false
  } catch {
    _ => true
  }
  @debug.assert_eq(invalid, true)
  @debug.assert_eq(called, 0)
}

///|
test "oversized escaped observations cannot become unreplayable records" {
  let long = String::make(180000, '\u0000')
  let rejected = try {
    ignore(
      @stream.check(b"ab", (_, c) => {
        code: "OK",
        value: if c.is_empty() {
          ""
        } else {
          long
        },
        events: [],
      }),
    )
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  @debug.assert_eq(rejected, true)
}

///|
test "pairwise checks distinguish the absence of a second cut within a small budget" {
  let bytes = @utf8.encode(String::make(257, 'x'))
  let limit = @stream.pairwise_limit(bytes.length())
  @debug.assert_eq(limit, 12)
  let rows = Array::make(256, 0)
  let mut mask = 1
  let mut calls = 0
  let r = @stream.check(
    bytes,
    (_, c) => {
      if !c.is_empty() {
        if calls % 2 == 0 {
          for k in c {
            rows[k - 1] = rows[k - 1] | mask
          }
          mask = mask << 1
        }
        calls += 1
      }
      { code: "OK", value: "", events: [], }
    },
    pairwise=true,
    limit~,
  )
  @debug.assert_eq(r.pairwise_complete, true)
  @debug.assert_eq(r.exhaustive, false)
  for i = 0; i < rows.length(); i = i + 1 {
    for j = 0; j < i; j = j + 1 {
      let both = rows[i] & rows[j]
      if both == 0 || both == rows[i] || both == rows[j] {
        fail("a pair is missing a nonempty assignment")
      }
    }
  }
  let obs = fn(_ : Bytes, _ : Array[Int32]) -> @stream.Observation {
    { code: "OK", value: "", events: [], }
  }
  let short = @stream.check(bytes, obs, pairwise=true, limit=limit - 1)
  @debug.assert_eq(short.pairwise_complete, false)
  @debug.assert_eq(@stream.pairwise_limit(4096), 16)
  @debug.assert_eq(@stream.pairwise_limit(2), 1)
  let r = @stream.check(b"abcdef", obs, pairwise=true)
  @debug.assert_eq(r.exhaustive, true)
  @debug.assert_eq(r.checked, 31)
  @debug.assert_eq(r.singles, 5)
  let r = @stream.check(
    b"abcdef",
    (_, c) => {
      code: if c.is_empty() {
        "A"
      } else {
        "B"
      },
      value: "",
      events: [],
    },
    pairwise=true,
  )
  @debug.assert_eq(r.status, "FAIL")
  @debug.assert_eq(r.pairwise_complete, false)
}
