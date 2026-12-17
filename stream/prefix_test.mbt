///|
fn same(_ : Bytes, _ : Array[Int32]) -> @stream.Observation {
  { code: "OK", value: "", events: [], }
}

///|
test "prefix search covers each nonempty plan once and accounts for controls separately" {
  let counts = Array::make(6, 0)
  let observe = fn(input : Bytes, c : Array[Int32]) {
    counts[input.length()] += 1
    same(input, c)
  }
  let full = @stream.check_prefixes(b"abcde", observe, limit=26)
  @debug.assert_eq(full.status, "PASS")
  @debug.assert_eq(full.checked, 26)
  @debug.assert_eq(full.eligible, 4)
  @debug.assert_eq(full.visited, 4)
  @debug.assert_eq(full.exhaustive, true)
  @debug.assert_eq(full.finding is None, true)
  @debug.assert_eq(counts, [0, 0, 4, 8, 16, 32])
  let less = @stream.check_prefixes(b"abcde", same, limit=25)
  @debug.assert_eq(less.exhaustive, false)
  @debug.assert_eq(less.checked, 25)
  let small = @stream.check_prefixes(b"abcde", same, limit=2)
  @debug.assert_eq(small.visited, 2)
  @debug.assert_eq(small.checked, 2)
  @debug.assert_eq(small.exhaustive, false)
}

///|
test "full document passes but an earlier endpoint loses a committed event" {
  let bug = fn(b : Bytes, c : Array[Int32]) -> @stream.Observation {
    {
      code: "OK",
      value: "",
      events: if b.length() == 4 && c.contains(2) {
        ["lost"]
      } else {
        []
      },
    }
  }
  @debug.assert_eq(@stream.check(b"abcdef", bug).status, "PASS")
  let r = @stream.check_prefixes(b"abcdef", bug, pairwise=true, limit=5)
  @debug.assert_eq(r.status, "FAIL")
  @debug.assert_eq(r.visited, 3)
  @debug.assert_eq(r.checked, 3)
  @debug.assert_eq(r.exhaustive, false)
  let found = r.finding.unwrap()
  @debug.assert_eq(found.original, b"abcd")
  @debug.assert_eq(found.cuts, [2])
  @debug.assert_eq(found.pairwise, true)
  let replay = @stream.verify_witness(found.to_json().stringify(), bug)
  @debug.assert_eq(replay.status, "FAIL")
}

///|
test "prefix domain rejects a whole run without eligible prefixes and filters reduction" {
  let mut calls = 0
  let obs = fn(b : Bytes, c : Array[Int32]) {
    calls += 1
    same(b, c)
  }
  let rejected = try {
    ignore(@stream.check_prefixes(b"ab", obs, domain=_ => false))
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  @debug.assert_eq(rejected, true)
  @debug.assert_eq(calls, 0)
  let r = @stream.check_prefixes(b"abcdef", obs, domain=b => b.length() == 3)
  @debug.assert_eq(r.eligible, 1)
  @debug.assert_eq(r.visited, 1)
  @debug.assert_eq(r.checked, 3)
  @debug.assert_eq(r.exhaustive, true)
  @debug.assert_eq(calls, 8)
  let no = @stream.check_prefixes(b"abc", (_, _) => {
    calls += 1
    { code: calls.to_string(), value: "", events: [], }
  })
  @debug.assert_eq(no.status, "UNSTABLE")
  @debug.assert_eq(no.checked, 0)
  @debug.assert_eq(no.exhaustive, false)
}
