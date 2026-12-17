///|
/// A single-use handoff to the caller. Dropping the step abandons this
/// search. There are no pending tasks, resources or global session keys.
struct Step[T] {
  mut pending : Action[T]?
}

///|
/// A completed result or a fresh observation request. Send one normalized
/// observation back to obtain the next step.
pub enum Action[T] {
  Done(T)
  Observe(Bytes, Array[Int32], (Observation) -> Step[T] raise StreamError)
}

///|
fn[T] finish(result : T) -> Step[T] {
  { pending: Some(Done(result)), }
}

///|
/// Issue a one-shot request. Neither the exposed plan nor the received event
/// queue shares mutable storage with the rest of the search.
fn[T] ask(
  data : Bytes,
  cuts : Array[Int32],
  then : (Observation) -> Step[T] raise StreamError,
) -> Step[T] {
  let mut pending = Some(then)
  let send = fn(result : Observation) -> Step[T] raise StreamError {
    guard pending is Some(accept) else {
      raise Invalid("observation already supplied")
    }
    pending = None
    accept({ ..result, events: result.events.copy(), })
  }
  { pending: Some(Observe(data, cuts, send)), }
}

///|
/// Copy a mutable schedule only when handing it to external code.
pub fn[T] Step::poll(self : Step[T]) -> Action[T] raise StreamError {
  match self.take() {
    Done(value) => Done(value)
    Observe(data, cuts, send) => Observe(data, cuts.copy(), send)
  }
}

///|
/// Internal consumers only read the plan or pass it to another step.
fn[T] Step::take(self : Step[T]) -> Action[T] raise StreamError {
  guard self.pending is Some(action) else {
    raise Invalid("step already consumed")
  }
  self.pending = None
  action
}

///|
/// Run this protocol on a synchronous observer.
pub fn[T] Step::run(
  self : Step[T],
  observe : (Bytes, Array[Int32]) -> Observation,
) -> T raise StreamError {
  for step = self {
    match step.poll() {
      Done(value) => break value
      Observe(data, cuts, send) => continue send(observe(data, cuts))
    }
  }
}

///|
/// Await each response before requesting another. Callback errors and
/// cancellation propagate to the caller without yielding a passing report.
pub async fn[T] Step::run_async(
  self : Step[T],
  observe : async (Bytes, Array[Int32]) -> Observation,
) -> T {
  for step = self {
    match step.poll() {
      Done(value) => break value
      Observe(data, cuts, send) => continue send(observe(data, cuts))
    }
  }
}

///|
fn[T] sample_pair(
  data : Bytes,
  cuts : Array[Int32],
  then : ((Observation, Observation)?) -> Step[T] raise StreamError,
) -> Step[T] {
  ask(data, [], a => {
    ask(data, [], again => {
      if a != again {
        return then(None)
      }
      if cuts.is_empty() {
        return then(Some((a, a)))
      }
      ask(data, cuts, b => {
        ask(data, cuts, second => {
          if b != second {
            then(None)
          } else {
            then(Some((a, b)))
          }
        })
      })
    })
  })
}

///|
/// Validate a single pair of schedules before asking for observations.
pub fn start_replay(
  data : Bytes,
  cuts : Array[Int32],
) -> Step[Difference?] raise StreamError {
  validate_cuts(data.length(), cuts)
  sample_pair(data, cuts.copy(), pair => {
    guard pair is Some((a, b)) else { raise Unstable }
    finish(difference(a, b))
  })
}
