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

///|
/// A fault interrupts the call before it consumes a short-read instruction.
test "read sweep counts pass-through calls and runs both modes on fresh plans" {
  let ops : Array[@stream.PartialOp[ReadError]] = [Limited(2)]
  let seen = []
  let count = @stream.sweep_reads(
    Interrupted,
    (plan, fault) => {
      ops.clear()
      let calls = []
      let read = fn() -> Int32 raise ReadError {
        plan.read(5, n => {
          calls.push(n)
          n
        }) catch {
          Interrupted => -1
          e => raise e
        }
      }
      seen.push(fault)
      let got = [read(), read(), read()]
      match fault {
        None => got == [2, 5, 5] && calls == [2, 5, 5]
        Some(Once(1)) => got == [-1, 2, 5] && calls == [2, 5]
        Some(Once(2)) => got == [2, -1, 5] && calls == [2, 5]
        Some(Once(3)) => got == [2, 5, -1] && calls == [2, 5]
        Some(Persistent(1)) => got == [-1, -1, -1] && calls.is_empty()
        Some(Persistent(2)) => got == [2, -1, -1] && calls == [2]
        Some(Persistent(3)) => got == [2, 5, -1] && calls == [2, 5]
        _ => false
      }
    },
    ops~,
    limit=3,
  )
  assert_eq(count, 3)
  assert_true(
    seen ==
    [
      None,
      Some(Once(1)),
      Some(Persistent(1)),
      Some(Once(2)),
      Some(Persistent(2)),
      Some(Once(3)),
      Some(Persistent(3)),
    ],
  )
}

///|
test "read sweep rejects vacuous, over-budget and unreachable fault checks" {
  for n in [0, 2] {
    let mut runs = 0
    try {
      ignore(
        @stream.sweep_reads(
          Interrupted,
          (plan, _) => {
            runs += 1
            for _ in 0..<n {
              ignore(plan.read(1, k => k))
            }
            true
          },
          limit=1,
        ),
      )
      fail("expected rejection before any fault run")
    } catch {
      @stream.Invalid(_) => assert_eq(runs, 1)
      e => raise e
    }
  }
  try {
    ignore(
      @stream.sweep_reads(
        Interrupted,
        (plan, fault) => {
          if fault is None {
            ignore(plan.read(1, k => k))
          }
          true
        },
        limit=1,
      ),
    )
    fail("a skipped call must never pass")
  } catch {
    @stream.Unstable => ()
    e => raise e
  }
}

///|
test "read sweep identifies a rejected point, preserves observer errors and replays one site" {
  try {
    ignore(@stream.PartialRead::new([], fault=(Once(0), Interrupted)))
    fail("accepted a zero-based fault")
  } catch {
    @stream.Invalid(_) => ()
    e => raise e
  }
  let fault = @stream.Persistent(2)
  let failed = try {
    ignore(
      @stream.sweep_reads(
        Interrupted,
        (plan, point) => {
          for _ in 0..<2 {
            ignore(plan.read(1, k => k)) catch {
              Interrupted => break
              e => raise e
            }
          }
          point != Some(fault)
        },
        limit=2,
      ),
    )
    false
  } catch {
    err => err.to_string().contains("read=2 mode=persistent")
  }
  assert_true(failed)
  let replay = @stream.PartialRead::new([], fault=(fault, Interrupted))
  assert_eq(replay.read(4, n => n), 4)
  for _ in 0..<2 {
    try {
      ignore(replay.read(4, n => n))
      fail("persistent fault disappeared")
    } catch {
      Interrupted => ()
      e => raise e
    }
  }
  try {
    ignore(
      @stream.sweep_reads(Interrupted, (_, _) => raise OtherFailure, limit=1),
    )
    fail("observer errors must propagate")
  } catch {
    OtherFailure => ()
    e => raise e
  }
}

///|
/// The first fault is exercised. A fresh consumer then stops early on the
/// second trial position, even though the control needed two calls.
test "a shorter replay cannot claim coverage for a later read" {
  let mut trials = 0
  try {
    ignore(
      @stream.sweep_reads(
        Interrupted,
        (plan, fault) => {
          trials += 1
          let calls = if fault is None { 2 } else { 1 }
          for _ in 0..<calls {
            ignore(plan.read(1, n => n)) catch {
              Interrupted => break
              e => raise e
            }
          }
          true
        },
        limit=2,
      ),
    )
    fail("missed fault on read two")
  } catch {
    @stream.Unstable => assert_eq(trials, 4)
    e => raise e
  }
}
