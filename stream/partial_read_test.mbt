///|
priv suberror ReadError {
  Interrupted
  OtherFailure
}

///|
/// Same script as partial-io's Hello, world! example, with a real cursor.
test "short read, interrupted call and transparent continuation" {
  let data = b"Hello, world!"
  let mut offset = 0
  let mut calls = 0
  let inner = fn(capacity : Int32) -> Bytes {
    calls += 1
    let start = offset
    offset = (start + capacity).min(data.length())
    data[start:offset].to_owned()
  }
  let plan : @stream.PartialRead[ReadError] = @stream.PartialRead::new([
    Limited(7),
    Err(Interrupted),
  ])
  assert_eq(plan.read(256, n => inner(n)), b"Hello, ")
  assert_eq(plan.remaining(), 1)
  try {
    ignore(plan.read(256, n => inner(n)))
    fail("expected a scripted interruption")
  } catch {
    Interrupted => ()
    e => raise e
  }
  assert_eq(calls, 1)
  assert_eq(offset, 7)
  assert_eq(plan.remaining(), 0)
  assert_eq(plan.read(256, n => inner(n)), b"world!")
  assert_eq(plan.read(256, n => inner(n)), b"")
}

///|
test "request cap, unlimited, explicit zero and exhausted script" {
  let ops : Array[@stream.PartialOp[ReadError]] = [
    Limited(12),
    Unlimited,
    Limited(0),
    Limited(1),
  ]
  let plan = @stream.PartialRead::new(ops)
  ops.clear()
  let seen = []
  let read = fn(n : Int32) -> Int32 {
    seen.push(n)
    n.min(2)
  }
  // The source can return less than either the limit or the request.
  assert_eq(plan.read(4, k => read(k)), 2)
  assert_eq(plan.read(5, k => read(k)), 2)
  assert_eq(plan.read(7, k => read(k)), 0)
  assert_eq(plan.read(7, k => read(k)), 1)
  assert_eq(plan.read(8, k => read(k)), 2)
  assert_eq(seen, [4, 5, 0, 1, 8])
}

///|
test "underlying error consumes its turn, skipped faults stay visible" {
  let plan : @stream.PartialRead[ReadError] = @stream.PartialRead::new([
    Limited(1),
    Err(Interrupted),
  ])
  try {
    let _ : Int32 = plan.read(8, _ => raise OtherFailure)
    fail("expected a source failure")
  } catch {
    OtherFailure => ()
    e => raise e
  }
  assert_eq(plan.remaining(), 1)
  try {
    ignore(plan.read(8, n => n))
    fail("expected the next scripted fault")
  } catch {
    Interrupted => ()
    e => raise e
  }
  assert_eq(plan.remaining(), 0)
}

///|
test "negative limits are rejected before a source is called" {
  try {
    let _ : @stream.PartialRead[ReadError] = @stream.PartialRead::new([
      Limited(-1),
    ])
    fail("expected an invalid plan")
  } catch {
    @stream.Invalid(_) => ()
    e => raise e
  }
}
