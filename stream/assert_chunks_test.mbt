///|
fn echo_feed(parts : Array[BytesView]) -> @stream.Observation {
  let mut bytes = b""
  for part in parts {
    bytes = bytes + part.to_owned()
  }
  { code: "OK", events: [], value: @utf8.decode_lossy(bytes), }
}

///|
test "chunk views preserve split UTF-8, include the empty feed, and do not alias the schedule" {
  let data = @utf8.encode("a雪")
  let expected = echo_feed([data[:]])
  let seen = []
  let report = @stream.start_check(data, limit=7).run_chunks(parts => {
    let answer = echo_feed(parts)
    assert_true(answer == expected)
    seen.push(parts.length())
    parts.clear()
    answer
  })
  assert_true(report.exhaustive && report.checked == 7)
  assert_true(seen.length() == 16 && seen.contains(4))
  let replay = @stream.start_replay(b"", []).run_chunks(parts => {
    assert_true(parts.length() == 1 && parts[0].length() == 0)
    echo_feed(parts)
  })
  assert_true(replay is None)
}

///|
test "strict partition assertions can check an independent oracle" {
  let data = @utf8.encode("a雪")
  let mut n = 0
  @stream.assert_chunks(
    data,
    parts => {
      n += 1
      echo_feed(parts)
    },
    expected={ code: "OK", events: [], value: "a雪", },
    exhaustive=true,
  )
  assert_eq(n, 16)
  let failed = try {
    @stream.assert_chunks(data, echo_feed, expected={
      code: "OK",
      value: "wrong",
      events: [],
    })
    false
  } catch {
    err => err.to_string().contains("ORACLE")
  }
  assert_true(failed)
}

///|
test "an observer can raise on a later feed without reporting PASS or reusing the step" {
  let search = @stream.start_check(b"abc")
  let mut n = 0
  let why = try {
    ignore(
      search.run_chunks(parts => {
        n += 1
        if parts.length() > 1 {
          fail("adapter stopped")
        }
        echo_feed(parts)
      }),
    )
    "returned"
  } catch {
    err => err.to_string()
  }
  assert_true(why.contains("adapter stopped") && n == 3)
  let consumed = try {
    ignore(search.run_chunks(echo_feed))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(consumed)
}

///|
test "a bounded success cannot silently stand in for exhaustive coverage" {
  let mut calls = 0
  let visit = fn(parts : Array[BytesView]) {
    calls += 1
    echo_feed(parts)
  }
  for data in [b"abcd", b"0123456789abcde"] {
    let rejected = try {
      @stream.assert_chunks(data, visit, limit=6, exhaustive=true)
      false
    } catch {
      @stream.Invalid(_) => true
      _ => false
    }
    assert_true(rejected)
  }
  assert_eq(calls, 0)
  @stream.assert_chunks(b"abcd", visit, limit=6)
  assert_eq(calls, 14)
}

///|
test "failure diagnostics name the schedule, never echo input, codes, or event text" {
  let raw = b"priv1234"
  let message = try {
    @stream.assert_chunks(
      raw,
      parts => {
        code: "private-code",
        value: "private-value",
        events: if parts.length() > 1 {
          ["private-event"]
        } else {
          []
        },
      },
      seed=123,
    )
    "returned"
  } catch {
    err => err.to_string()
  }
  for label in ["FAIL", "EVENT_COUNT", "seed=123", "cuts=[", "event=0"] {
    assert_true(message.contains(label))
  }
  for secret in ["priv", "cHJpdjEyMzQ=", "private-code", "private-event"] {
    assert_false(message.contains(secret))
  }
}

///|
test "unstable observers and domain errors cannot pass a chunk assertion" {
  let mut n = 0
  let instability = try {
    @stream.assert_chunks(b"abc", _ => {
      n += 1
      { code: "OK", value: n.to_string(), events: [], }
    })
    false
  } catch {
    err => err.to_string().contains("UNSTABLE")
  }
  assert_true(instability && n == 2)
  let invalid = try {
    @stream.assert_chunks(b"abc", echo_feed, domain=_ => false)
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(invalid)
}

///|
test "an oracle cannot be rewritten by domain or observer side effects" {
  let rows = ["expected"]
  let answer : @stream.Observation = { code: "OK", value: "", events: rows, }
  let rejected = try {
    @stream.assert_chunks(b"ab", _ => answer, expected=answer, domain=_ => {
      rows[0] = "actual"
      true
    })
    false
  } catch {
    err =>
      err.to_string().contains("ORACLE") && err.to_string().contains("event=0")
  }
  assert_true(rejected)
}

///|
test "a reduced chunk witness replays on views and passes on a repaired consumer" {
  let bad = fn(parts : Array[BytesView]) -> @stream.Observation {
    let lost = parts.length() >= 3
    { code: "EOF", value: "", events: if lost { [] } else { ["record"] }, }
  }
  let good = fn(_ : Array[BytesView]) -> @stream.Observation {
    { code: "EOF", value: "", events: ["record"], }
  }
  let valid = fn(b : Bytes) { b.length() >= 2 }
  let report = @stream.start_check(b"123456789", pairwise=true, domain=valid).run_chunks(
    bad,
  )
  assert_eq(report.status, "FAIL")
  assert_true(report.data.length() < 9 && report.cuts.length() == 2)
  let saved = report.to_json().stringify()
  assert_eq(
    @stream.start_verify(saved, domain=valid).run_chunks(bad).status,
    "FAIL",
  )
  assert_eq(
    @stream.start_verify(saved, domain=valid).run_chunks(good).status,
    "PASS",
  )
}

///|
test "exhaustive chunk assertions include the last schedule at the upper bound" {
  let mut n = 0
  @stream.assert_chunks(
    b"0123456789abcd",
    _ => {
      n += 1
      { code: "EOF", value: "", events: [], }
    },
    exhaustive=true,
    pairwise=true,
  )
  assert_eq(n, 16384)
}

///|
test "an isolated byte in a failing feed reports both necessary cuts" {
  let message = try {
    @stream.assert_chunks(
      b"abcd",
      parts => {
        let lost = parts.any(part => part.length() == 1 && part[0] == b'c')
        { code: "EOF", value: "", events: if lost { [] } else { ["row"] }, }
      },
      exhaustive=true,
      limit=7,
    )
    "returned"
  } catch {
    err => err.to_string()
  }
  assert_true(message.contains("cuts=[1,2,3]"))
  assert_true(message.contains("reducedBytes=4 reducedCuts=[2,3]"))
}
