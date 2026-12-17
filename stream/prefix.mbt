///|
/// The prefix ending immediately after byte n is a fresh end-of-stream
/// observation. A finding is a normal replayable report for that prefix.
pub(all) struct PrefixReport {
  status : String
  source_bytes : Int32
  eligible : Int32
  visited : Int32
  checked : Int32
  exhaustive : Bool
  finding : Report?
}

///|
/// Water-fill the nonempty plan budget. Small inputs saturate quickly.
/// If we cannot afford one plan per endpoint, spread them across the range.
fn prefix_budgets(lengths : Array[Int32], limit : Int32) -> Array[Int32] {
  let count = lengths.length()
  let budgets = Array::make(count, 0)
  if limit < count {
    for i = 0; i < limit; i = i + 1 {
      budgets[i * (count - 1) / (limit - 1).max(1)] = 1
    }
    return budgets
  }
  let mut remaining = limit
  let mut active = count
  // Capacities decrease with length, so saturated endpoints form a suffix.
  while remaining > 0 && active > 0 {
    let share = (remaining / active).max(1)
    let mut next_active = active
    for i = 0; i < active && remaining > 0; i = i + 1 {
      let cap = (1 << (lengths[i] - 1).min(14)) - 1
      let extra = share.min(remaining).min(cap - budgets[i])
      budgets[i] += extra
      remaining -= extra
      if budgets[i] == cap {
        next_active = next_active.min(i)
      }
    }
    active = next_active
  }
  budgets
}

///|
/// Test deliverable prefixes without multiplying the plan budget by input
/// length. The caller decides which endpoints and byte edits are valid.
/// With no domain all lengths >= 2 are eligible and bytes are never edited.
pub fn check_prefixes(
  data : Bytes,
  observe : (Bytes, Array[Int32]) -> Observation,
  mode~ : CheckMode = Strict,
  seed~ : Int32 = 20261213,
  limit~ : Int32 = 256,
  shrink~ : Int32 = 128,
  pairwise~ : Bool = false,
  domain? : (Bytes) -> Bool,
) -> PrefixReport raise StreamError {
  start_prefixes(data, mode~, seed~, limit~, shrink~, pairwise~, domain?).run(
    observe,
  )
}

///|
/// Start a prefix search under one shared budget.
pub fn start_prefixes(
  data : Bytes,
  mode~ : CheckMode = Strict,
  seed~ : Int32 = 20261213,
  limit~ : Int32 = 256,
  shrink~ : Int32 = 128,
  pairwise~ : Bool = false,
  domain? : (Bytes) -> Bool,
) -> Step[PrefixReport] raise StreamError {
  validate_search(data.length(), limit, shrink, DEEP_BYTES)
  let lengths = []
  for n = data.length(); n >= 2; n = n - 1 {
    if domain is Some(ok) && !ok(data[0:n].to_owned()) {
      continue
    }
    lengths.push(n)
  }
  if lengths.is_empty() {
    raise Invalid("no eligible prefix with at least two bytes")
  }
  let budgets = prefix_budgets(lengths, limit)
  fn advance(
    index : Int32,
    visited : Int32,
    checked : Int32,
    exhaustive : Bool,
  ) -> Step[PrefixReport] raise StreamError {
    let mut i = index
    while i < lengths.length() && budgets[i] == 0 {
      i += 1
    }
    if i == lengths.length() {
      return finish({
        status: "PASS",
        source_bytes: data.length(),
        eligible: lengths.length(),
        visited,
        checked,
        exhaustive: exhaustive && visited == lengths.length(),
        finding: None,
      })
    }
    let task = begin_search(
      data[0:lengths[i]].to_owned(),
      mode~,
      seed~,
      limit=budgets[i],
      shrink~,
      json_mode=false,
      pairwise~,
      domain?,
    )
    task.chain(r => {
      if r.status == "PASS" {
        advance(
          i + 1,
          visited + 1,
          checked + r.checked,
          exhaustive && r.exhaustive,
        )
      } else {
        finish({
          status: r.status,
          source_bytes: data.length(),
          eligible: lengths.length(),
          visited: visited + 1,
          checked: checked + r.checked,
          exhaustive: false,
          finding: Some(r),
        })
      }
    })
  }
  advance(0, 0, 0, true)
}

///|
fn[A, B] Step::chain(
  self : Step[A],
  next : (A) -> Step[B] raise StreamError,
) -> Step[B] raise StreamError {
  match self.take() {
    Done(value) => next(value)
    Observe(data, cuts, send) => {
      let forward = fn(o : Observation) -> Step[B] raise StreamError {
        send(o).chain(next)
      }
      { pending: Some(Observe(data, cuts, forward)), }
    }
  }
}

///|
pub fn PrefixReport::to_json(self : PrefixReport) -> Json {
  {
    "status": self.status,
    "sourceBytes": self.source_bytes,
    "eligible": self.eligible,
    "visited": self.visited,
    "checked": self.checked,
    "exhaustive": self.exhaustive,
    "finding": self.finding.map(r => r.to_json()).unwrap_or(Json::null()),
  }
}
