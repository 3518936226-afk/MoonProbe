///|
test "quick checks sample the control and every success once" {
  let mut calls = 0
  let observe = fn(_ : Array[BytesView]) -> @stream.Observation {
    calls += 1
    { code: "ok", value: "", events: [], }
  }
  @stream.assert_chunks(b"abcd", observe, limit=6, mode=@stream.Quick)
  assert_eq(calls, 7)
}

///|
test "quick checks confirm both sides before reporting a failure" {
  for drift in [false, true] {
    let mut calls = 0
    let r = @stream.check(
      b"xy",
      (_, cuts) => {
        calls += 1
        let lost = !cuts.is_empty() && (!drift || calls == 2)
        { code: if lost { "lost" } else { "ok" }, value: "", events: [], }
      },
      mode=@stream.Quick,
      shrink=0,
    )
    assert_eq(calls, 4)
    if drift {
      assert_eq(r.status, "UNSTABLE")
      assert_true(r.difference is None)
    } else {
      assert_eq(r.status, "FAIL")
    }
  }
}

///|
test "a large quick search can shrink and replay its own witness" {
  let data = Bytes::make(32768, b'x')
  let broken = fn(_ : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    {
      code: if cuts.is_empty() {
        "ok"
      } else {
        "lost"
      },
      value: "",
      events: [],
    }
  }
  let r = @stream.check(data, broken, mode=@stream.Quick, limit=1, shrink=1)
  assert_eq(r.status, "FAIL")
  assert_true(r.cuts.length() < r.original_cuts.length())
  let verified = @stream.verify_witness(r.to_json().stringify(), broken)
  assert_eq(verified.status, "FAIL")
  let budget = @stream.pairwise_limit(data.length())
  let ok = @stream.check(
    data,
    (b, _) => broken(b, []),
    mode=@stream.Quick,
    pairwise=true,
    limit=budget,
  )
  assert_true(ok.pairwise_complete && ok.checked == 19)
}

///|
test "prefix search checks eligibility once per endpoint" {
  let mut checks = 0
  let mut reads = 0
  let report = @stream.start_prefixes(b"abcd", mode=@stream.Quick, limit=3, domain=b => {
    checks += 1
    b.length() >= 2
  }).run_chunks(_ => {
    reads += 1
    { code: "ok", value: "", events: [], }
  })
  assert_eq(checks, 3)
  assert_eq(reads, 6)
  assert_eq(report.visited, 3)
}

///|
test "deep checks reject oversized inputs before invoking an observer" {
  let big = Bytes::make(4097, b'x')
  let mut reads = 0
  let observe = fn(_ : Bytes, _ : Array[Int32]) -> @stream.Observation {
    reads += 1
    { code: "ok", value: "", events: [], }
  }
  let rejected = try {
    ignore(@stream.check_prefixes(big, observe))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(rejected && reads == 0)
}
