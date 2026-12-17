///|
priv struct Counts {
  mut frames : Int32
  mut refusals : Int32
  mut recoveries : Int32
}

///|
fn fault(code : String, offset : Int32) -> @stream.Observation {
  { code, value: offset.to_string(), events: [], }
}

///|
/// Reparse the emitted document independently of the repair library. Preserve
/// number tokens in comparisons; a Double alone can hide precision loss.
fn strict(text : String) -> String? {
  Some(
    @json.parse(text, reject_duplicate_keys=true, preserve_number_repr=true).stringify(),
  ) catch {
    _ => None
  }
}

///|
/// Snapshot state belongs to this consumer. Never move it forward on Err,
/// never replace it with the answer produced by the parser under test.
fn exercise(
  data : Bytes,
  cuts : Array[Int32],
  drop~ : Bool = false,
  counts? : Counts,
) -> @stream.Observation {
  let parts = @stream.text_chunks(data, cuts) catch {
    _ => return fault("decode", 0)
  }
  let stream = @repair.RepairStream::new()
  let mut state = Json::null()
  let mut source = ""
  let mut seen = false
  let mut gap = false
  for i, part in parts {
    source += part
    let at = source.length()
    if stream.push(part) is Err(_) {
      return fault("push", at)
    }
    let preview = stream.preview()
    let batch = @repair.repair(source)
    if preview != batch {
      return fault("prefix-batch", at)
    }
    match (preview, stream.next_patches()) {
      (Err(e), Err(other)) if e == other => {
        gap = seen
        if counts is Some(c) {
          c.refusals += 1
        }
      }
      (Ok(report), Ok(frame)) if report == frame.report => {
        // A controlled delivery fault used only in the positive control.
        let n = frame.patches.length()
        let omit = drop && i > 0 && cuts[i - 1] == 2 && n > 0
        let end = if omit { n - 1 } else { n }
        let original = state.stringify()
        guard @repair.apply_json_patches(state, frame.patches[:end]) is Ok(next) else {
          return fault("apply", at)
        }
        if original != state.stringify() {
          return fault("mutated", at)
        }
        if strict(report.json) != Some(report.value.stringify()) {
          return fault("invalid-json", at)
        }
        if next.stringify() != report.value.stringify() {
          return fault("snapshot", at)
        }
        if counts is Some(c) {
          c.frames += 1
          if gap {
            c.recoveries += 1
          }
        }
        state = next
        seen = true
        gap = false
      }
      _ => return fault("preview-frame", at)
    }
  }
  if @utf8.encode(source) != data {
    return fault("bytes", source.length())
  }
  let terminal = stream.finalize()
  if terminal != @repair.repair(source) {
    return fault("terminal-batch", source.length())
  }
  match terminal {
    Ok(report) =>
      { code: "ok", value: report.json, events: [state.stringify()], }
    Err(e) =>
      { code: "rejected", value: @json.to_json(e).stringify(), events: [], }
  }
}

///|
fn observe(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  exercise(data, cuts)
}

///|
fn injected() -> Json raise {
  let data = b"[12]"
  let faulty = fn(d, cuts) { exercise(d, cuts, drop=true) }
  let result = @stream.check(data, faulty, seed=20261213)
  assert_true(result.status == "FAIL" && result.cuts == [2])
  guard @stream.replay(result.data, result.cuts, faulty) is Some(diff) else {
    fail("dropped patch should be detectable")
  }
  assert_true(diff.kind == "CODE" && diff.observed == "snapshot")
  { "cuts": result.cuts, "fault": diff.observed }
}

///|
fn run() -> Json raise {
  let samples : Array[(String, String)] = [
    ("[12]", "ok"),
    ("{\"n\":-1.20e+3,\"id\":9007199254740993}", "ok"),
    ("{\"城市\":\"广州🌅\",\"a/b~\":[true,null,{\"\":\"雪\"}]}", "ok"),
    ("[\"a\\\"b\",\"\\u4e2d\\n\\uD83C\\uDF11\"]", "ok"),
    ("{tool:'search',args:{city:'广州',tags:['🌕',", "ok"),
    ("{\"amount\":1e", "rejected"),
    ("{\"x\":1,\"x\":2}", "rejected"),
    ("\uFEFF{\"a\":2}", "ok"),
    ("[{\"value\":3},4,]", "ok"),
    ("{\"msg\":\"未完", "ok"),
  ]
  let counts : Counts = { frames: 0, refusals: 0, recoveries: 0, }
  let mut checked = 0
  let mut repaired = 0
  let mut rejected = 0
  for i, sample in samples {
    let (text, expected) = sample
    let data = @utf8.encode(text)
    let whole = observe(data, [])
    guard whole.code == expected else {
      fail("sample \{i} expected \{expected}, got \{whole.code} \{whole.value}")
    }
    match @repair.repair(text) {
      Ok(report) => if !report.edits.is_empty() { repaired += 1 }
      Err(_) => rejected += 1
    }
    let result = @stream.check(data, observe, seed=20261213, limit=64)
    guard result.status == "PASS" && result.checked > 0 else {
      fail("sample \{i} failed: \{result.to_json().stringify()}")
    }
    checked += result.checked
    let cuts = Array::makei(data.length() - 1, j => j + 1)
    assert_true(exercise(data, cuts, counts~) == whole)
  }
  assert_true(counts.frames > 0 && counts.refusals > 0 && counts.recoveries > 0)
  assert_true(repaired > 0 && rejected > 0)
  {
    "consumer": "ZSY2221/json_repair@0.5.0",
    "seed": 20261213,
    "cases": samples.length(),
    "checked": checked,
    "repaired": repaired,
    "rejected": rejected,
    "frames": counts.frames,
    "refusals": counts.refusals,
    "recoveries": counts.recoveries,
    "injected": injected(),
    "status": "PASS",
  }
}

///|
fn main {
  try run() catch {
    err => abort("json_repair integration failed: \{err}")
  } noraise {
    summary => println(summary.stringify())
  }
}
