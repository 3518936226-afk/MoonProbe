///|
/// The original plan is the *only* failure. Each successful proposal must be
/// rejected so a certified result has to exhaust the deletion space.
fn trace(
  input : Bytes,
  cuts : Array[Int32],
  edit : Bool,
  budget : Int32,
) -> Json raise {
  let mut controls = 0
  let ready = fn(b : Bytes) -> @stream.Observation {
    controls += 1
    { code: "OK", value: b.length().to_string(), events: ["ready"], }
  }
  let spec = if edit {
    @stream.Reference::new("trace/v1", ready, domain=_ => true)
  } else {
    @stream.Reference::new("trace/v1", ready)
  }
  let seen : Array[Json] = []
  let mut calls = 0
  let mut last = (input, cuts)
  let observe = fn(b : Bytes, c : Array[Int32]) -> @stream.Observation {
    if calls % 2 == 0 {
      last = (b, c.copy())
      // A length represents the input prefix only after bytewise comparison.
      // Keep full base64 for all other values, including non-UTF8 data.
      if input.has_prefix(b) {
        seen.push([b.length(), c])
      } else {
        seen.push([@base64.encode(b), c])
      }
    } else if last.0 != b || last.1 != c {
      abort("observer calls did not form a pair")
    }
    calls += 1
    let events = if b == input && c == cuts { [] } else { ["ready"] }
    { code: "OK", value: b.length().to_string(), events, }
  }
  let estimate = spec.exact_budget(input, cuts~)
  if controls != 0 {
    abort("planning called the model")
  }
  let result = spec.compare(input, observe, cuts~, shrink=budget)
  if result.status != "FAIL" ||
    result.data != input ||
    result.cuts != cuts ||
    result.original != input ||
    result.original_cuts != cuts ||
    controls != calls ||
    calls != 2 * (result.attempts + 2) {
    abort("wrong failure, changed input or inconsistent callback count")
  }
  [
    result.minimal,
    result.budget_hit,
    result.attempts,
    Json::array(seen),
    estimate.unwrap_or(-1),
  ]
}

///|
fn run() -> Unit raise {
  for item in examples() {
    let (b, cuts, edit, budget) = item
    println(trace(b, cuts, edit, budget).stringify())
  }
}

///|
fn main {
  run() catch {
    e => abort(e.to_string())
  }
}
