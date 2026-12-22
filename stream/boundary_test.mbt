///|
/// All 256 binary labellings, including reversals and disconnected pass sets.
/// Endpoints with the same label do not justify a claim about the interior.
test "bracket an adjacent transition without assuming monotonicity" {
  let keep : @stream.Observation = { code: "limit", value: "", events: ["a"], }
  let drop = { ..keep, events: [], }
  let data = b"abcdefgh"
  for mask in 0..<256 {
    let passes = fn(k : Int32) { (mask & (1 << (k - 1))) != 0 }
    let mut calls = 0
    let observe = fn(input : Bytes, cuts : Array[Int32]) {
      calls += 1
      let k = if cuts.is_empty() { input.length() } else { cuts[0] }
      if passes(k) {
        keep
      } else {
        drop
      }
    }
    let result = @stream.locate_boundary(
      data,
      observe,
      left=1,
      right=8,
      expected=keep,
    )
    match result {
      @stream.Adjacent(passing~, failing~, failure~) => {
        assert_true(passes(1) != passes(8))
        assert_true(passes(passing) && !passes(failing))
        assert_true((passing - failing).abs() == 1 && failure == drop)
        assert_true(calls >= 8 && calls <= 10 && calls % 2 == 0)
      }
      @stream.Unbracketed => assert_true(passes(1) == passes(8) && calls == 4)
      @stream.OtherOutcome(_) => fail("binary observer returned a third result")
    }
  }
}

///|
test "a third observation cannot silently change the target failure" {
  let ok : @stream.Observation = { code: "limit", value: "", events: ["a"], }
  let lost = { ..ok, events: [], }
  let observe = fn(_ : Bytes, cuts : Array[Int32]) {
    match cuts {
      [] => lost
      [2] => { ..lost, value: "different", }
      _ => ok
    }
  }
  assert_true(
    @stream.locate_boundary(b"abcd", observe, left=1, right=4, expected=ok)
    is @stream.OtherOutcome(2),
  )
  // Both endpoints fail the contract, despite different observed outcomes.
  assert_true(
    @stream.locate_boundary(b"abcd", observe, left=2, right=4, expected=ok)
    is @stream.Unbracketed,
  )
}

///|
test "reused mutable observations cannot mask drift at a midpoint" {
  let ok : @stream.Observation = { code: "limit", value: "", events: ["a"], }
  let scratch = ["a"]
  let observe = fn(_ : Bytes, cuts : Array[Int32]) {
    match cuts {
      [] => scratch[0] = "other"
      [2] => scratch[0] = if scratch[0] == "a" { "other" } else { "a" }
      _ => scratch[0] = "a"
    }
    { ..ok, events: scratch, }
  }
  try {
    ignore(
      @stream.locate_boundary(b"abcd", observe, left=1, right=4, expected=ok),
    )
    fail("drift should invalidate the pair")
  } catch {
    @stream.Unstable => ()
    e => raise e
  }
}

///|
test "invalid intervals fail before observing and n denotes a whole read" {
  let ok : @stream.Observation = { code: "ok", value: "", events: [], }
  let plans = []
  let observe = fn(_ : Bytes, cuts : Array[Int32]) {
    plans.push(cuts)
    if cuts.is_empty() {
      ok
    } else {
      { ..ok, code: "error", }
    }
  }
  for (left, right) in [(0, 1), (1, 1), (2, 1), (1, 3)] {
    try {
      ignore(
        @stream.locate_boundary(b"ab", observe, left~, right~, expected=ok),
      )
      fail("expected invalid interval")
    } catch {
      @stream.Invalid(_) => ()
      e => raise e
    }
  }
  assert_true(plans.is_empty())
  let result = @stream.locate_boundary(
    b"ab",
    observe,
    left=1,
    right=2,
    expected=ok,
  )
  assert_true(result is @stream.Adjacent(passing=2, failing=1, ..))
  assert_true(plans == [[1], [1], [], []])
}

///|
/// A consumer may reuse the array that held its reference run. Clearing
/// that array must not reverse which side of the boundary lost a row.
test "the expected rows are frozen before the first boundary read" {
  let events = ["a"]
  let expected : @stream.Observation = { code: "limit", value: "", events, }
  let result = @stream.locate_boundary(
    b"ab",
    (_, cuts) => {
      events.clear()
      { ..expected, events: if cuts.is_empty() { [] } else { ["a"] }, }
    },
    left=1,
    right=2,
    expected~,
  )
  assert_true(result is @stream.Adjacent(passing=1, failing=2, ..))
}
