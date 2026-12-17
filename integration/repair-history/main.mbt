///|
/// Small overlapping-quote example adapted from upstream's regression cases.
/// The two reasoning blocks and the payload have independent boundaries.
let drafts = "<think><think>\"\n</think>\n'\n</think>\n"

///|
let payload = "{\"\":\"'\"}"

///|
/// An independently known preamble is followed by exactly one JSON object.
/// Never require partial previews to be equal across different prefixes.
fn complete_object(prefix : String) -> Bool {
  if !prefix.has_prefix(drafts) {
    return false
  }
  let tail = prefix[:].exact_view(start=drafts.length()).to_owned()
  let parsed = @json.parse(tail, reject_duplicate_keys=true) catch {
    _ => return false
  }
  parsed is Object(_)
}

///|
fn observe(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  let policy = @repair.RepairOptions::default().with_ignore_think_blocks(true)
  let stream = @repair.RepairStream::with_policy(policy)
  let chunks = @stream.text_chunks(data, cuts) catch {
    _ => abort("invalid fixture")
  }
  let mut source = ""
  let mut missed = false
  for i, chunk in chunks {
    stream.push(chunk).unwrap()
    source += chunk
    // A caller polls while awaiting more data. At EOF it asks for the final report.
    if i + 1 < chunks.length() && complete_object(source) {
      let checkpoint = stream.status()
      if !checkpoint.stable || checkpoint.stable_offset != source.length() {
        missed = true
      }
    }
  }
  let result = stream.finalize().unwrap()
  if result != @repair.repair_with_policy(source, policy).unwrap() ||
    result.json != payload {
    abort("unexpected terminal result")
  }
  {
    code: if missed {
      "MISSED_CHECKPOINT"
    } else {
      "ok"
    },
    value: result.json,
    events: [],
  }
}

///|
fn run() -> Json raise {
  let prefix = drafts + payload
  let data = @utf8.encode(prefix + "\n")
  let allowed = fn(bytes : Bytes) { bytes == data }
  let result = @stream.check(
    data,
    observe,
    seed=20261213,
    limit=128,
    domain=allowed,
  )
  let hits = []
  for cut in 1..<data.length() {
    if @stream.replay(data, [cut], observe) is Some(_) {
      hits.push(cut)
    }
  }
  let original = match @env.get_env_var("MOONPROBE_HISTORY_WITNESS") {
    Some(raw) => raw
    None => {
      guard result.status == "FAIL" else {
        fail("use scripts/repair-history.py to supply the old witness")
      }
      result.to_json().stringify()
    }
  }
  let verification = @stream.verify_witness(original, observe, domain=allowed)
  assert_true(verification.status == result.status)
  let policy = @repair.RepairOptions::default().with_ignore_think_blocks(true)
  let probe = @repair.RepairStream::with_policy(policy)
  probe.push(prefix).unwrap()
  let state = probe.status()
  assert_true(complete_object(prefix))
  assert_true(
    @repair.repair_with_policy(prefix, policy).unwrap().json == payload,
  )
  let whole = observe(data, [])
  {
    "check": result.to_json(),
    "verification": verification.to_json(),
    "bytes": data.length(),
    "singletonHits": hits,
    "stable": state.stable,
    "offset": state.stable_offset,
    "final": whole.value,
  }
}

///|
fn main {
  try run() catch {
    err => abort("repair history check failed: \{err}")
  } noraise {
    summary => println(summary.stringify())
  }
}
