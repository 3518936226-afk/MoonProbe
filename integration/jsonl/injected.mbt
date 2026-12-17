///|
/// Positive control in the consumer only. Simulate an application losing
/// its final event when delivery required more than one nonempty read.
async fn lose_last(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  let reads = []
  let result = exercise(data, cuts, reads~)
  if result.code == "OK" &&
    result.events.length() >= 2 &&
    reads.filter(n => n > 0).length() > 1 {
    ignore(result.events.pop())
  }
  result
}

///|
async fn injection() -> Json {
  let data = b"1\n2"
  let report = @stream.start_check(data, limit=8, shrink=32).run_async(
    lose_last,
  )
  guard report.status == "FAIL" && report.difference is Some(diff) else {
    fail("missing event loss")
  }
  assert_true(
    diff.kind == "EVENT_COUNT" &&
    diff.event == 1 &&
    diff.expected_item == Some("2") &&
    diff.actual_item is None,
  )
  assert_true(
    report.data == data && report.original_cuts == [1, 2] && report.cuts == [2],
  )
  let witness = report.to_json()
  let raw = witness.stringify()
  let before = @stream.start_verify(raw).run_async(lose_last)
  let after = @stream.start_verify(raw).run_async(observe)
  assert_true(
    before.status == "FAIL" &&
    before.original == Some(diff) &&
    before.reduced == Some(diff),
  )
  assert_true(
    after.status == "PASS" && after.original is None && after.reduced is None,
  )
  { "replayed": before.status, "restored": after.status, "witness": witness }
}
