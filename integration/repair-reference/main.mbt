///|
/// First upstream overlapping-quote regression, with no trailing whitespace.
let drafts = "<think><think>{\"draft\":\"unfinished\n</think>\n{'next':'\n</think>\n"

///|
let answer = "{\"answer\":\"'body\"}"

///|
let reduced_answer = "{\"\":\"'\"}"

///|
fn lowercase(s : String) -> Bool {
  for c in s {
    if c < 'a' || c > 'z' {
      return false
    }
  }
  true
}

///|
/// Hold the two drafts fixed. The first quote of either kind in the answer
/// must be followed by a letter or a double quote, never a valid boundary
/// for the corresponding unfinished draft string.
fn allowed(data : Bytes) -> Bool {
  let source = @utf8.decode(data, ignore_bom=false) catch { _ => return false }
  guard source.has_prefix(drafts) else { return false }
  let tail = source[:].exact_view(start=drafts.length()).to_owned()
  let parsed = @json.parse(tail, reject_duplicate_keys=true) catch {
    _ => return false
  }
  guard parsed is Object(fields) && fields.length() == 1 else { return false }
  for key, field in fields {
    guard field is String(value) && value.has_prefix("'") else { return false }
    return lowercase(key) &&
      lowercase(value[:].exact_view(start=1).to_owned()) &&
      tail == "{\"" + key + "\":\"" + value + "\"}"
  }
  false
}

///|
/// The domain has one complete visible object, ending at the last ASCII unit.
fn expected(data : Bytes) -> @stream.Observation {
  { code: "STABLE", value: data.length().to_string(), events: [], }
}

///|
fn observe(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  let policy = @repair.RepairOptions::default().with_ignore_think_blocks(true)
  let stream = @repair.RepairStream::with_policy(policy)
  let chunks = @stream.text_chunks(data, cuts) catch {
    _ => abort("invalid plan")
  }
  for chunk in chunks {
    stream.push(chunk).unwrap()
  }
  // Poll after the same complete prefix for every plan, before closing input.
  let status = stream.status()
  let source = chunks.join("")
  let tail = source[:].exact_view(start=drafts.length()).to_owned()
  if @utf8.encode(source) != data || stream.finalize().unwrap().json != tail {
    abort("the final object changed")
  }
  {
    code: if status.stable {
      "STABLE"
    } else {
      "PENDING"
    },
    value: status.stable_offset.to_string(),
    events: [],
  }
}

///|
fn run() -> Json raise {
  let data = @utf8.encode(drafts + answer)
  let small = @utf8.encode(drafts + reduced_answer)
  assert_true(allowed(data) && allowed(small))
  for bad in ["", "{}", "{\"key\":\"abc\"}", "{\"key\":\"',\"}", answer + "\n"] {
    assert_false(allowed(@utf8.encode(drafts + bad)))
  }
  assert_false(allowed(data[:data.length() - 1].to_owned()))
  let check = @stream.check(
    data,
    observe,
    seed=20261213,
    limit=128,
    pairwise=true,
  )
  let spec = @stream.Reference::new(
    "overlapping-drafts/1",
    expected,
    domain=allowed,
  )
  let dense = Array::makei(data.length() - 1, i => i + 1)
  let comparison = spec.compare(data, observe, cuts=dense, shrink=4096)
  let raw = match @env.get_env_var("MOONPROBE_REFERENCE_WITNESS") {
    Some(saved) => saved
    None => {
      assert_eq(comparison.status, "FAIL")
      assert_true(comparison.data == small && comparison.cuts.is_empty())
      comparison.to_json().stringify()
    }
  }
  let replay = spec.verify(raw, observe)
  let checkpoints : Array[Json] = []
  for input in [data, small] {
    let whole = observe(input, [])
    let target = expected(input)
    let mut pairs = 0
    for a in 1..<input.length() {
      assert_true(observe(input, [a]) == whole)
      for b in (a + 1)..<input.length() {
        assert_true(observe(input, [a, b]) == whole)
        pairs += 1
      }
    }
    checkpoints.push({
      "bytes": input.length(),
      "expected": target.code,
      "expectedOffset": target.value,
      "whole": whole.code,
      "offset": whole.value,
      "singleCuts": input.length() - 1,
      "doubleCuts": pairs,
    })
  }
  {
    "check": check.to_json(),
    "comparison": comparison.to_json(),
    "verification": replay.to_json(),
    "checkpoints": checkpoints,
  }
}

///|
fn main {
  try run() catch {
    err => abort("reference regression failed: \{err}")
  } noraise {
    summary => println(summary.stringify())
  }
}
