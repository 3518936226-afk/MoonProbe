///|
/// Return only stable, comparable events. Raw callback timing and partial
/// deltas are not usually independent of the feed schedule.
#derive(Eq)
pub(all) struct Observation {
  code : String
  value : String
  events : Array[String]
}

///|
/// A failure signature. event is zero-based, or -1 outside the event stream.
#derive(Eq)
pub(all) struct Difference {
  kind : String
  event : Int32
  control : String
  observed : String
  expected_item : String?
  actual_item : String?
}

///|
pub(all) struct Report {
  status : String
  checked : Int32
  covered : Int32
  singles : Int32
  exhaustive : Bool
  pairwise : Bool
  pairwise_complete : Bool
  original : Bytes
  original_cuts : Array[Int32]
  data : Bytes
  cuts : Array[Int32]
  difference : Difference?
  attempts : Int32
  budget_hit : Bool
  seed : Int32
}

///|
fn difference(a : Observation, b : Observation) -> Difference? {
  let diff = fn(kind, event) -> Difference? {
    let item = fn(o : Observation) -> String? {
      if event >= 0 {
        o.events.get(event)
      } else if kind == "VALUE" {
        Some(o.value)
      } else {
        None
      }
    }
    Some({
      kind,
      event,
      control: a.code,
      observed: b.code,
      expected_item: item(a),
      actual_item: item(b),
    })
  }
  if a.code != b.code {
    return diff("CODE", -1)
  }
  for i = 0; i < a.events.length().min(b.events.length()); i = i + 1 {
    if a.events[i] != b.events[i] {
      return diff("EVENT", i)
    }
  }
  if a.events.length() != b.events.length() {
    return diff("EVENT_COUNT", a.events.length().min(b.events.length()))
  }
  if a.value != b.value {
    return diff("VALUE", -1)
  }
  None
}

///|
/// Evaluate both schedules twice. Reject unstable replay instead of reporting
/// an intermittent mismatch as a deterministic witness.
pub fn replay(
  data : Bytes,
  cuts : Array[Int32],
  observe : (Bytes, Array[Int32]) -> Observation,
) -> Difference? raise StreamError {
  start_replay(data, cuts).run(observe)
}

///|
/// Compare partitions against the unsplit input, stopping at the first
/// reproducible difference. The search budget excludes control and replay.
pub fn check(
  data : Bytes,
  observe : (Bytes, Array[Int32]) -> Observation,
  seed~ : Int32 = 20261213,
  limit~ : Int32 = 256,
  shrink~ : Int32 = 128,
  json_mode~ : Bool = false,
  pairwise~ : Bool = false,
  domain? : (Bytes) -> Bool,
) -> Report raise StreamError {
  start_check(data, seed~, limit~, shrink~, json_mode~, pairwise~, domain?).run(
    observe,
  )
}

///|
priv struct Search {
  data : Bytes
  seed : Int32
  shrink : Int32
  json_mode : Bool
  pairwise : Bool
  domain : ((Bytes) -> Bool)?
  plans : Iter[Array[Int32]]
  baseline : Observation
  mut checked : Int32
  mut singles : Int32
}

///|
/// Start a new search without invoking the observer. A synchronous domain,
/// if supplied, decides which payloads can be tested before each request.
pub fn start_check(
  data : Bytes,
  seed~ : Int32 = 20261213,
  limit~ : Int32 = 256,
  shrink~ : Int32 = 128,
  json_mode~ : Bool = false,
  pairwise~ : Bool = false,
  domain? : (Bytes) -> Bool,
) -> Step[Report] raise StreamError {
  validate_search(data.length(), limit, shrink)
  if (json_mode && !valid_json(data)) || (domain is Some(ok) && !ok(data)) {
    raise Invalid("input outside shrink domain")
  }
  ask(data, [], baseline => {
    let search : Search = {
      data,
      seed,
      shrink,
      json_mode,
      pairwise,
      domain,
      baseline,
      plans: plans(data.length() - 1, seed, limit, pairwise),
      checked: 0,
      singles: 0,
    }
    ask(data, [], repeated => {
      if repeated != baseline {
        search.report([], None, unstable=true)
      } else {
        search.probe()
      }
    })
  })
}

///|
fn Search::probe(self : Search) -> Step[Report] raise StreamError {
  guard self.plans.next() is Some(cuts) else { return self.report([], None) }
  self.checked += 1
  if cuts.length() == 1 {
    self.singles += 1
  }
  ask(self.data, cuts, actual => {
    ask(self.data, cuts, repeated => {
      if actual != repeated {
        return self.report(cuts, None, unstable=true)
      }
      guard difference(self.baseline, actual) is Some(signature) else {
        return self.probe()
      }
      self.confirm(cuts, signature, actual)
    })
  })
}

///|
fn Search::confirm(
  self : Search,
  bad : Array[Int32],
  signature : Difference,
  actual : Observation,
) -> Step[Report] {
  ask(self.data, [], control => {
    if self.baseline != control {
      return self.report(bad, None, unstable=true)
    }
    ask(self.data, bad, again => {
      if actual != again {
        return self.report(bad, None, unstable=true)
      }
      let edits = Reduction::new(
        { data: self.data, cuts: bad, },
        self.shrink,
        self.domain is Some(_) || self.json_mode,
        self.json_mode,
      )
      self.reduce(bad, signature, edits, (self.baseline, actual))
    })
  })
}

///|
/// Unusable candidates are skipped iteratively. Only observations suspend
/// the search, so long streaks of rejected edits cannot grow the call stack.
fn Search::reduce(
  self : Search,
  bad : Array[Int32],
  signature : Difference,
  edits : Reduction,
  accepted : (Observation, Observation),
) -> Step[Report] {
  while edits.propose() is Some(next) {
    if next.cuts.is_empty() {
      continue
    }
    let same = next.data == self.data
    if self.json_mode && !same && !valid_json(next.data) {
      continue
    }
    if self.domain is Some(ok) && !ok(next.data) {
      continue
    }
    let observe = fn(control : Observation) {
      ask(next.data, next.cuts, actual => {
        if difference(control, actual) == Some(signature) {
          edits.accept(next)
          self.reduce(bad, signature, edits, (control, actual))
        } else {
          self.reduce(bad, signature, edits, accepted)
        }
      })
    }
    if same {
      return observe(self.baseline)
    }
    return ask(next.data, [], control => observe(control))
  }
  let best = edits.best
  sample_pair(best.data, best.cuts, result => {
    self.report(bad, Some(signature), unstable=result != Some(accepted), edits~)
  })
}

///|
fn Search::report(
  self : Search,
  bad : Array[Int32],
  signature : Difference?,
  unstable~ : Bool = false,
  edits? : Reduction,
) -> Step[Report] raise StreamError {
  let { data, checked, singles, pairwise, seed, .. } = self
  let m = data.length() - 1
  let (best, attempts, budget_hit) = match edits {
    Some(state) => (state.best, state.visits, state.hit)
    None => ({ data, cuts: bad, }, 0, false)
  }
  let report : Report = {
    status: if unstable {
      "UNSTABLE"
    } else if bad.is_empty() {
      "PASS"
    } else {
      "FAIL"
    },
    checked,
    covered: if checked > 0 {
      m
    } else {
      0
    },
    singles,
    exhaustive: !unstable && m <= 13 && checked == (1 << m) - 1,
    pairwise,
    pairwise_complete: !unstable &&
    (singles == m || (pairwise && checked >= pairwise_limit(data.length()))),
    original: data,
    original_cuts: bad.copy(),
    data: best.data,
    cuts: best.cuts,
    difference: if unstable {
      None
    } else {
      signature
    },
    attempts,
    budget_hit,
    seed,
  }
  validate_failure_size(report.difference, () => report.to_json())
  finish(report)
}

///|
fn validate_failure_size(
  difference : Difference?,
  encode : () -> Json,
) -> Unit raise StreamError {
  // Bound the actual serialized record, including escape expansion and one
  // trailing LF. Cheap ordinary failures cannot approach the 1 MiB limit:
  // four fields at < 40000 UTF-16 units each take < 960000 bytes escaped,
  // leaving room for two Base64 payloads, all offsets and fixed metadata.
  if difference is Some(d) {
    let large = fn(x : String?) { x is Some(s) && s.length() >= 40000 }
    if d.control.length() >= 40000 ||
      d.observed.length() >= 40000 ||
      large(d.expected_item) ||
      large(d.actual_item) {
      let raw = encode().stringify()
      if raw.length() >= 1048576 || @utf8.encode(raw).length() >= 1048576 {
        raise Invalid("report exceeds 1 MiB, normalize observations")
      }
    }
  }
}

///|
/// Explicit replay data. Keep in a trusted local corpus: payloads are not redacted.
pub fn Report::to_json(self : Report) -> @json.Json {
  let diff = self.difference.map(d => d.to_json()).unwrap_or(Json::null())
  {
    "format": 1,
    "status": self.status,
    "checked": self.checked,
    "covered": self.covered,
    "singles": self.singles,
    "exhaustive": self.exhaustive,
    "pairwise": self.pairwise,
    "pairwiseComplete": self.pairwise_complete,
    "original": @base64.encode(self.original),
    "originalCuts": self.original_cuts,
    "bytes": @base64.encode(self.data),
    "cuts": self.cuts,
    "difference": diff,
    "attempts": self.attempts,
    "budgetHit": self.budget_hit,
    "seed": self.seed,
  }
}

///|
fn validate_search(
  n : Int32,
  limit : Int32,
  shrink : Int32,
) -> Unit raise StreamError {
  if n > 4096 {
    raise Invalid("payload exceeds 4096 bytes")
  }
  if n < 2 {
    raise Invalid("check requires two or more bytes")
  }
  if limit < 1 || limit > 8192 || shrink < 0 || shrink > 4096 {
    raise Invalid("limit must be 1..8192 and shrink must be 0..4096")
  }
}
