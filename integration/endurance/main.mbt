///|
// These four RC1 intrinsics implement a deterministic, single-threaded test
// scheduler. Each search owns one slot and can be resumed only once per yield.
fn run_async(f : async () -> Unit noraise + nocancel) = "%async.run"

///|
async fn[X] capture(
  f : async () -> X,
  handler~ : async () -> X nocancel,
) -> X nocancel = "%async.capture_cancellation"

///|
async fn suspend_once(
  put : ((Unit) -> Unit) -> Unit,
) -> Unit noraise + nocancel = "%async.suspend"

///|
async fn[X] cancel() -> X noraise = "%async.raise_cancellation_signal"

///|
#cfg(target="native")
extern "C" fn live() -> Int32 = "mp_live"

///|
#cfg(target="wasm")
fn live() -> Int32 = "(func (result i32) (i32.shl (memory.size) (i32.const 16)))"

///|
#cfg(target="wasm-gc")
fn live() -> Int32 {
  -1
}

///|
suberror Stop {
  Raised
}

///|
#derive(Eq)
enum Outcome {
  Pass
  Throw
  Cancel
}

///|
struct State {
  mut passed : Int32
  mut raised : Int32
  mut cancelled : Int32
  mut callbacks : Int32
  mut resumes : Int32
  mut pending_bytes : Int32
}

///|
async fn single(
  s : State,
  slot : Ref[(() -> Unit)?],
  seed : Int32,
  limit : Int32,
  interval : Int32,
  mode : Outcome,
) -> Unit {
  let data = Bytes::make(4096, seed.to_byte())
  let label = String::make(8192, 'x') + seed.to_string()
  let mut calls = 0
  let end = 2 + 2 * limit
  let step = @stream.start_check(data, seed~, limit~, shrink=0, pairwise=true)
  let result = step.run_async((b, c) => {
    calls += 1
    s.callbacks += 1
    guard b.length() == 4096 && b[0] == seed.to_byte() else {
      abort("input changed")
    }
    guard c.is_empty() == (calls <= 2) else { abort("wrong schedule") }
    if interval > 0 && calls % interval == 0 {
      suspend_once(k => {
        guard slot.val is None else { abort("overwrite pending callback") }
        slot.val = Some(() => k(()))
      })
    }
    // Interrupt the second observation of the very last plan.
    if calls == end {
      if mode == Throw {
        raise Raised
      }
      if mode == Cancel {
        return cancel()
      }
    }
    { code: "OK", value: label, events: [label], }
  })
  guard mode == Pass else { abort("interrupted search returned a report") }
  guard result.status == "PASS" &&
    result.checked == limit &&
    calls == end &&
    result.seed == seed else {
    abort("bad result")
  }
  s.passed += 1
}

///|
fn batch(modes : Array[Outcome], limit : Int32, interval : Int32) -> State {
  let width = modes.length()
  let slots : Array[Ref[(() -> Unit)?]] = Array::makei(width, _ => Ref(None))
  let s : State = {
    passed: 0,
    raised: 0,
    cancelled: 0,
    callbacks: 0,
    resumes: 0,
    pending_bytes: 0,
  }
  for i in 0..<width {
    let mode = modes[i]
    let slot = slots[i]
    run_async(() => {
      capture(() => single(s, slot, i, limit, interval, mode), handler=() => {
        guard mode == Cancel else { abort("wrong session cancelled") }
        s.cancelled += 1
      }) catch {
        Raised => {
          guard mode == Throw else { abort("wrong session raised") }
          s.raised += 1
        }
        e => abort(e.to_string())
      }
    })
  }
  let mut rounds = 0
  while true {
    let mut ready = 0
    for slot in slots {
      if slot.val is Some(k) {
        slot.val = None
        ready += 1
        s.resumes += 1
        k()
      }
    }
    if ready == 0 {
      break
    }
    guard ready == width else { abort("lost concurrent search") }
    rounds += 1
    if rounds == 5 {
      s.pending_bytes = live()
    }
    guard rounds <= 16386 else { abort("too many resumes") }
  }
  guard s.passed + s.raised + s.cancelled == width else {
    abort("session did not terminate")
  }
  guard s.callbacks == width * (2 + 2 * limit) else { abort("callback count") }
  s
}

///|
fn record(name : String, s : State) -> Unit {
  let m = live()
  let row : Json = {
    "phase": name,
    "passed": s.passed,
    "threw": s.raised,
    "cancelled": s.cancelled,
    "calls": s.callbacks,
    "resumes": s.resumes,
    "held": s.pending_bytes,
    "post": m,
  }
  println(row.stringify())
}

///|
fn main {
  let mixed = [Pass, Throw, Cancel]
  let group = Array::makei(30, i => mixed[i % 3])
  record("warm", batch(mixed, 16, 1))
  record("yield-all", batch([Pass], 8192, 1))
  record("throw-last", batch([Throw], 8192, 1))
  record("cancel-last", batch([Cancel], 8192, 1))
  record("concurrent-max", batch(mixed, 8192, 17))
  for i in 0..<12 {
    record("round-" + i.to_string(), batch(group, 64, 1))
  }
  for i in 0..<3 {
    record("no-yield-" + i.to_string(), batch([Pass], 8192, 0))
  }
  println("DONE")
}
