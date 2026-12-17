///|
/// Run a search, replay or verification with a synchronous byte consumer.
/// The views borrow the immutable input. Each call gets its own array. An
/// empty replay has one empty view. Finish the decoder once per call.
/// Exceptions propagate without becoming observations or passing results.
pub fn[T] Step::run_chunks(
  self : Step[T],
  observe : (Array[BytesView]) -> Observation raise?,
) -> T raise {
  for step = self {
    match step.take() {
      Done(value) => break value
      Observe(data, cuts, send) => {
        let parts = []
        let mut start = 0
        for stop in cuts {
          parts.push(data[start:stop])
          start = stop
        }
        parts.push(data[start:])
        continue send(observe(parts))
      }
    }
  }
}

///|
/// Check one fixture in a test. Create a fresh decoder for every invocation.
/// An optional expected result checks the original unsplit input, including
/// all stable events. It is never applied to a reduced input.
///
/// Quick checks deterministic successes once and confirms a difference before shrinking.
/// The default budget is 256 split schedules. With exhaustive=true, require
/// 2..14 bytes and test all nonempty cut sets unless a failure stops the run.
/// An explicit insufficient budget raises Invalid before invoking the caller.
///
/// Diagnostics include offsets and sizes. Payloads and observation strings
/// stay out of assertion messages. Observer errors propagate unchanged.
/// For the complete report use start_check(...).run_chunks(observe).
pub fn assert_chunks(
  data : Bytes,
  observe : (Array[BytesView]) -> Observation raise?,
  expected? : Observation,
  mode~ : CheckMode = Strict,
  exhaustive~ : Bool = false,
  seed~ : Int32 = 20261213,
  limit? : Int32,
  shrink~ : Int32 = 128,
  json_mode~ : Bool = false,
  pairwise~ : Bool = false,
  domain? : (Bytes) -> Bool,
) -> Unit raise {
  let n = data.length()
  let budget = if exhaustive {
    if n < 2 || n > 14 {
      raise Invalid("exhaustive requires 2..14 bytes")
    }
    let required = (1 << (n - 1)) - 1
    if limit is Some(k) && k < required {
      raise Invalid("exhaustive requires at least \{required} schedules")
    }
    limit.unwrap_or(required)
  } else {
    limit.unwrap_or(256)
  }
  // Snapshot the oracle before even a domain predicate gets control.
  let mut oracle = expected.map(o => { ..o, events: o.events.copy(), })
  let search = start_check(
    data,
    mode~,
    seed~,
    limit=budget,
    shrink~,
    json_mode~,
    pairwise~,
    domain?,
  )
  let report = search.run_chunks(parts => {
    let result = observe(parts)
    if oracle is Some(want) {
      oracle = None
      if difference(want, result) is Some(d) {
        fail("MoonProbe ORACLE \{d.kind} event=\{d.event} bytes=\{n}")
      }
    }
    result
  })
  if report.status != "PASS" {
    let reason = match report.difference {
      Some(d) => " \{d.kind} event=\{d.event}"
      None => ""
    }
    let offsets = fn(cuts : Array[Int32]) {
      if cuts.length() <= 16 {
        cuts.map(k => k.to_string()).join(",")
      } else {
        "\{cuts.length()} offsets"
      }
    }
    fail(
      "MoonProbe \{report.status}\{reason} bytes=\{n} seed=\{seed} limit=\{budget} pairwise=\{pairwise} checked=\{report.checked} cuts=[\{offsets(report.original_cuts)}] reducedBytes=\{report.data.length()} reducedCuts=[\{offsets(report.cuts)}]",
    )
  }
  if exhaustive && !report.exhaustive {
    fail("MoonProbe INCOMPLETE checked=\{report.checked}")
  }
}
