///|
test "a fixed schedule can be compared across readers even after a discrepancy" {
  let data = b"record\nanother"
  let via_search = []
  let _ = @stream.check(
    data,
    (_, cuts) => {
      if !cuts.is_empty() {
        via_search.push(cuts)
      }
      { code: "ok", value: "", events: [], }
    },
    mode=@stream.Quick,
    seed=42,
    limit=12,
    pairwise=true,
  )
  let plans = @stream.cut_plans(data.length(), seed=42, limit=12, pairwise=true)
  let all = plans.collect()
  assert_eq(all.length(), 12)
  assert_true(all == via_search)
  let first = all[0]
  first[0] = 0
  assert_true(all[1:].iter().all(cuts => cuts[0] > 0))
  // The unsplit control belongs to the caller. Two bytes have one split.
  assert_true(@stream.cut_plans(2, limit=4).collect() == [[1]])
}

///|
test "cut plan bounds are checked before iteration" {
  for (n, count) in [(1, 1), (32769, 1), (4, 0), (4, 8193)] {
    try {
      ignore(@stream.cut_plans(n, limit=count))
      fail("expected invalid cut plan bounds")
    } catch {
      @stream.Invalid(_) => ()
      e => raise e
    }
  }
}
