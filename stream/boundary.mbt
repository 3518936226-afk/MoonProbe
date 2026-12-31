///|
/// Offsets count bytes consumed by the first read. Adjacent carries the exact
/// non-matching observation, even when both sides report the same error.
pub enum Boundary {
  Adjacent(passing~ : Int32, failing~ : Int32, failure~ : Observation)
  Unbracketed
  OtherOutcome(Int32)
}

///|
/// Bisect two single-split schedules on identical bytes. Pass means equality
/// to the explicit contract; neither endpoint is assumed to be correct.
/// An offset of data.length() is the unsplit read. Probe each offset twice.
/// Returns one local transition, not necessarily the first or only one.
pub fn locate_boundary(
  data : Bytes,
  observe : (Bytes, Array[Int32]) -> Observation,
  left~ : Int32,
  right~ : Int32,
  expected~ : Observation,
) -> Boundary raise StreamError {
  let n = data.length()
  validate_cuts(n, if right == n { [left] } else { [left, right] })
  let wanted = { ..expected, events: expected.events.copy(), }
  let sample = fn(k : Int32) -> Observation raise StreamError {
    let read = fn() { observe(data, if k == n { [] } else { [k] }) }
    let first = read()
    let saved = { ..first, events: first.events.copy(), }
    if read() != saved {
      raise Unstable
    }
    saved
  }
  let a = sample(left)
  let b = sample(right)
  let (good, bad, failure) = match (a == wanted, b == wanted) {
    (true, false) => (left, right, b)
    (false, true) => (right, left, a)
    _ => return Unbracketed
  }
  // Retain opposite labels, in either order. No monotonicity assumption.
  for passing = good, failing = bad {
    if (passing - failing).abs() == 1 {
      break Adjacent(passing~, failing~, failure~)
    }
    let mid = (passing + failing) / 2
    let actual = sample(mid)
    if actual == wanted {
      continue mid, failing
    }
    if actual != failure {
      break OtherOutcome(mid)
    }
    continue passing, mid
  }
}
