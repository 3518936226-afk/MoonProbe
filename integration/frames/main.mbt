///|
suberror ReceiverClosed

///|
/// Each message in this fixture starts with a one-byte UTF-8 payload length.
/// Fresh queues and decoder state make every observation independent.
async fn read_frames(
  data : Bytes,
  cuts : Array[Int32],
  reset~ : Bool = false,
) -> @stream.Observation {
  let chunks = @stream.chunks(data, cuts)
  let queue : @async.Queue[Bytes?] = @async.Queue(kind=Blocking(1))
  @async.with_task_group(group => {
    group.spawn_bg(() => {
      for chunk in chunks {
        queue.put(Some(chunk))
      }
      queue.put(None)
    })
    let events = []
    let body : Array[Byte] = []
    let mut remaining = 0
    while queue.get() is Some(chunk) {
      // Inject the application mistake of forgetting a partial frame on read.
      if reset {
        remaining = 0
        body.clear()
      }
      for byte in chunk {
        if remaining == 0 {
          remaining = byte.to_int()
        } else {
          body.push(byte)
          remaining -= 1
        }
        if remaining == 0 {
          events.push(@utf8.decode(Bytes::from_array(body), ignore_bom=false))
          body.clear()
        }
      }
    }
    {
      code: if remaining == 0 {
        "OK"
      } else {
        "INCOMPLETE"
      },
      value: "",
      events,
    }
  })
}

///|
async fn faulty(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  read_frames(data, cuts, reset=true)
}

///|
priv struct Sessions {
  cancel_at : Int32
  cancelled : Bool
  cleanup : Bool
  concurrent : Bool
  consumed : Bool
  other_calls : Int32
  other_plans : Int32
}

///|
/// No sleeps. The second search cancels the first while it waits on the gate.
async fn concurrent_checks(data : Bytes) -> Sessions {
  let ready : @async.Queue[Unit] = @async.Queue(kind=Blocking(1))
  let gate : @async.Queue[Unit] = @async.Queue(kind=Blocking(0))
  let stalled = @stream.start_check(data)
  let mut calls = 0
  let mut cancelled = false
  let mut cleaned = false
  let mut overlap = false
  let mut healthy_calls = 0
  let success = @async.with_task_group(group => {
    let task = group.spawn(() => {
      defer {
        cleaned = true
      }
      let result = @async.handle_cancellation(() => {
        stalled.run_async((b, c) => {
          calls += 1
          if calls == 3 {
            ready.put(())
            gate.get()
          }
          read_frames(b, c)
        })
      })
      cancelled = result is None
    })
    ready.get()
    @stream.start_check(data).run_async((b, c) => {
      healthy_calls += 1
      if healthy_calls == 1 {
        overlap = calls == 3 && !cleaned
        task.cancel()
      }
      read_frames(b, c)
    })
  })
  assert_true(overlap && cancelled && cleaned && calls == 3)
  assert_true(
    success.status == "PASS" && success.checked == 15 && success.exhaustive,
  )
  assert_true(healthy_calls == 32)
  let consumed = try {
    ignore(stalled.poll())
    false
  } catch {
    @stream.Invalid(_) => true
    _ => false
  }
  assert_true(consumed)
  {
    cancel_at: calls,
    cancelled,
    cleanup: cleaned,
    concurrent: overlap,
    consumed,
    other_calls: healthy_calls,
    other_plans: success.checked,
  }
}

///|
/// A transport exception must escape as the original error, even after a pass.
async fn closed_queue(data : Bytes) -> (Int32, Bool) {
  let broken : @async.Queue[Unit] = @async.Queue(kind=Blocking(1))
  broken.close(error=ReceiverClosed)
  let mut calls = 0
  let propagated = try {
    ignore(
      @stream.start_prefixes(data, limit=4).run_async((b, c) => {
        calls += 1
        if b.length() < data.length() {
          broken.get()
        }
        read_frames(b, c)
      }),
    )
    false
  } catch {
    ReceiverClosed => true
    _ => false
  }
  assert_true(propagated && calls == 5)
  (calls, propagated)
}

///|
async fn main {
  let data = b"\x02AB\x01Z"
  let whole = read_frames(data, [])
  assert_true(whole.code == "OK" && whole.events == ["AB", "Z"])
  assert_true(faulty(data, []) == whole)
  let s = concurrent_checks(data)
  let (error_at, typed) = closed_queue(data)
  let failed = @stream.start_check(data).run_async(faulty)
  guard failed.difference is Some(d) else { fail("expected a lost frame") }
  assert_true(failed.status == "FAIL" && failed.cuts == [4])
  assert_true(
    d.kind == "CODE" && d.control == "OK" && d.observed == "INCOMPLETE",
  )
  let witness = failed.to_json()
  let raw = witness.stringify()
  let before = @stream.start_verify(raw).run_async(faulty)
  let after = @stream.start_verify(raw).run_async((b, c) => read_frames(b, c))
  assert_true(before.status == "FAIL" && after.status == "PASS")
  let result : Json = {
    "status": "PASS",
    "wholeEvents": whole.events,
    "cancelAt": s.cancel_at,
    "cancelled": s.cancelled,
    "cleanup": s.cleanup,
    "concurrent": s.concurrent,
    "consumed": s.consumed,
    "otherCalls": s.other_calls,
    "otherPlans": s.other_plans,
    "errorAt": error_at,
    "typedQueueError": typed,
    "witness": witness,
    "before": before.status,
    "after": after.status,
  }
  println(result.stringify())
}
