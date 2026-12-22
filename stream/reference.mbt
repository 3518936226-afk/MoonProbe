///|
/// A deterministic whole-input specification with a caller-owned revision.
/// Use a new name when the expected semantics change. A domain or JSON mode
/// explicitly allows the reducer to ask about new (shorter) byte strings.
struct Reference {
  name : String
  expected : (Bytes) -> Observation
  domain : ((Bytes) -> Bool)?
  json_mode : Bool
}

///|
/// A differential check of one concrete input and delivery plan. A zero-cut
/// example means the disagreement also occurs without fragmentation.
pub(all) struct Comparison {
  reference : String
  status : String
  original : Bytes
  original_cuts : Array[Int32]
  data : Bytes
  cuts : Array[Int32]
  difference : Difference?
  attempts : Int32
  budget_hit : Bool
  minimal : Bool
}

///|
pub fn Reference::new(
  name : String,
  expected : (Bytes) -> Observation,
  domain? : (Bytes) -> Bool,
  json_mode~ : Bool = false,
) -> Reference raise StreamError {
  if name.is_empty() || name.length() > 128 {
    raise Invalid("reference name must be 1..128 printable ASCII characters")
  }
  for i = 0; i < name.length(); i = i + 1 {
    if name[i] < 33 || name[i] > 126 {
      raise Invalid("reference name must use visible ASCII")
    }
  }
  { name, expected, domain, json_mode, }
}

///|
fn Reference::allows(self : Reference, data : Bytes) -> Bool {
  if self.json_mode && !valid_json(data) {
    return false
  }
  match self.domain {
    Some(ok) => ok(data)
    None => true
  }
}

///|
fn Reference::control(
  self : Reference,
  data : Bytes,
) -> Observation raise StreamError {
  let result = (self.expected)(data)
  let saved = { ..result, events: result.events.copy(), }
  if saved != (self.expected)(data) {
    raise Unstable
  }
  saved
}

///|
fn[T] Reference::sample(
  self : Reference,
  plan : Partition,
  then : ((Observation, Observation)) -> Step[T] raise StreamError,
) -> Step[T] raise StreamError {
  let expected = self.control(plan.data)
  ask(plan.data, plan.cuts, first => {
    ask(plan.data, plan.cuts, again => {
      if first != again {
        raise Unstable
      }
      then((expected, first))
    })
  })
}

///|
/// Compare with a separate reference even if every split would agree.
/// The default plan is the unsplit input. No partition search is implied.
pub fn Reference::compare(
  self : Reference,
  data : Bytes,
  observe : (Bytes, Array[Int32]) -> Observation,
  cuts~ : Array[Int32] = [],
  shrink~ : Int32 = 128,
) -> Comparison raise StreamError {
  self.start_compare(data, cuts~, shrink~).run(observe)
}

///|
pub fn Reference::start_compare(
  self : Reference,
  data : Bytes,
  cuts~ : Array[Int32] = [],
  shrink~ : Int32 = 128,
) -> Step[Comparison] raise StreamError {
  validate_cuts(data.length(), cuts, max_bytes=DEEP_BYTES)
  let plan = { data, cuts: cuts.copy(), }
  if shrink < 0 || shrink > 4096 {
    raise Invalid("shrink must be 0..4096")
  }
  if !self.allows(data) {
    raise Invalid("input outside reference domain")
  }
  self.sample(plan, pair => {
    let (control, actual) = pair
    let signature = difference(control, actual)
    guard signature is Some(diff) else {
      return finish(comparison(self.name, plan, plan, None, 0, false))
    }
    let ordered = exact_candidates(
      plan,
      self.domain is Some(_) || self.json_mode,
      shrink,
    )
    let edits = Reduction::new(
      plan,
      shrink,
      self.domain is Some(_) || self.json_mode,
      self.json_mode,
      allow_empty=true,
      ordered?,
    )
    self.minimize(plan, pair, diff, edits, pair)
  })
}

///|
fn comparison(
  name : String,
  original : Partition,
  best : Partition,
  diff : Difference?,
  attempts : Int32,
  budget_hit : Bool,
  minimal~ : Bool = false,
) -> Comparison {
  {
    reference: name,
    status: if diff is None {
      "PASS"
    } else {
      "FAIL"
    },
    original: original.data,
    original_cuts: original.cuts.copy(),
    data: best.data,
    cuts: best.cuts,
    difference: diff,
    attempts,
    budget_hit,
    minimal,
  }
}

///|
/// Check both sides of each candidate twice. A changed input requires an
/// explicit shrink policy. The original and chosen example are reconfirmed.
fn Reference::minimize(
  self : Reference,
  original : Partition,
  initial : (Observation, Observation),
  signature : Difference,
  edits : Reduction,
  accepted : (Observation, Observation),
) -> Step[Comparison] raise StreamError {
  while edits.propose() is Some(next) {
    if !self.allows(next.data) {
      continue
    }
    return self.sample(next, pair => {
      let (control, actual) = pair
      if next.data == edits.best.data && control != accepted.0 {
        raise Unstable
      }
      if difference(control, actual) == Some(signature) {
        edits.accept(next)
        self.minimize(original, initial, signature, edits, pair)
      } else {
        self.minimize(original, initial, signature, edits, accepted)
      }
    })
  }
  let best = edits.best
  let result = comparison(
    self.name,
    original,
    best,
    Some(signature),
    edits.visits,
    edits.hit,
    minimal=edits.ordered is Some(_),
  )
  validate_failure_size(result.difference, () => result.to_json())
  self.sample(original, first => {
    if first != initial {
      raise Unstable
    }
    if best.data == original.data && best.cuts == original.cuts {
      return finish(result)
    }
    self.sample(best, second => {
      if second != accepted {
        raise Unstable
      }
      finish(result)
    })
  })
}

///|
/// Replay only reference failures. A format 1 witness uses its own unsplit
/// implementation as the control and must never be reinterpreted here.
pub fn Reference::verify(
  self : Reference,
  raw : String,
  observe : (Bytes, Array[Int32]) -> Observation,
) -> Verification raise StreamError {
  self.start_verify(raw).run(observe)
}

///|
pub fn Reference::start_verify(
  self : Reference,
  raw : String,
) -> Step[Verification] raise StreamError {
  let obj = read_failure(raw, 2)
  if read_string(obj, "reference") != self.name {
    raise Invalid("witness: different reference")
  }
  let expected = read_signature(@probe.field(obj, "difference"))
  let a = read_partition(obj, "original", "originalCuts", allow_whole=true)
  let b = read_partition(obj, "bytes", "cuts", allow_whole=true)
  if !reachable(a, b) {
    raise Invalid("witness: unreachable reduction")
  }
  if !self.allows(a.data) || !self.allows(b.data) {
    raise Invalid("input outside replay domain")
  }
  self.sample(a, first => {
    let original = difference(first.0, first.1)
    if a.data == b.data && a.cuts == b.cuts {
      return finish(verdict(expected, original, original))
    }
    self.sample(b, second => {
      if a.data == b.data && first.0 != second.0 {
        raise Unstable
      }
      finish(verdict(expected, original, difference(second.0, second.1)))
    })
  })
}

///|
pub fn Comparison::to_json(self : Comparison) -> Json {
  {
    "format": 2,
    "reference": self.reference,
    "status": self.status,
    "original": @base64.encode(self.original),
    "originalCuts": self.original_cuts,
    "bytes": @base64.encode(self.data),
    "cuts": self.cuts,
    "difference": self.difference.map(d => d.to_json()).unwrap_or(Json::null()),
    "attempts": self.attempts,
    "budgetHit": self.budget_hit,
    "minimal": self.minimal,
  }
}
