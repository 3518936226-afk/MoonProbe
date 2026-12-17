///|
/// Compare a persisted pair of witnesses. A small example can be fixed even
/// though the exact original feed still exhibits the same defect.
pub(all) struct Verification {
  status : String
  expected : Difference
  original : Difference?
  reduced : Difference?
}

///|
fn read_string(obj : Json, key : String) -> String raise StreamError {
  guard @probe.field(obj, key) is String(s) else {
    raise Invalid("witness: expected string " + key)
  }
  s
}

///|
fn read_item(obj : Json, key : String) -> String? raise StreamError {
  match @probe.obj(obj).get(key) {
    Some(Null) => None
    Some(String(s)) => Some(s)
    _ => raise Invalid("witness: missing or invalid " + key)
  }
}

///|
fn exact_int(x : Json, error : String) -> Int32 raise StreamError {
  guard x is Number(d, repr~) else { raise Invalid(error) }
  if !d.is_finite() || d.floor() != d || d.abs() > 2147483647.0 {
    raise Invalid(error)
  }
  let n = d.to_int()
  if repr is Some(token) && token != n.to_string() {
    raise Invalid(error)
  }
  n
}

///|
fn read_signature(v : Json) -> Difference raise StreamError {
  let d : Difference = {
    kind: read_string(v, "kind"),
    event: exact_int(@probe.field(v, "event"), "witness: invalid event"),
    control: read_string(v, "control"),
    observed: read_string(v, "observed"),
    expected_item: read_item(v, "expectedItem"),
    actual_item: read_item(v, "actualItem"),
  }
  let same_code = d.control == d.observed
  let valid = match (d.kind, d.expected_item, d.actual_item) {
    ("CODE", None, None) => !same_code && d.event == -1
    ("VALUE", Some(x), Some(y)) => same_code && d.event == -1 && x != y
    ("EVENT", Some(x), Some(y)) => same_code && d.event >= 0 && x != y
    ("EVENT_COUNT", None, Some(_)) | ("EVENT_COUNT", Some(_), None) =>
      same_code && d.event >= 0
    _ => false
  }
  if !valid {
    raise Invalid("witness: inconsistent difference")
  }
  d
}

///|
fn read_partition(
  obj : Json,
  data_key : String,
  cuts_key : String,
  allow_whole~ : Bool = false,
) -> Partition raise StreamError {
  let encoded = read_string(obj, data_key)
  let max_bytes = if allow_whole { DEEP_BYTES } else { SEARCH_BYTES }
  if encoded.length() > (max_bytes + 2) / 3 * 4 {
    raise Invalid("witness: oversized payload")
  }
  let data = @base64.decode(encoded) catch {
    _ => raise Invalid("witness: base64")
  }
  if (!allow_whole && data.length() < 2) || @base64.encode(data) != encoded {
    raise Invalid("witness: non-canonical or out-of-range payload")
  }
  guard @probe.field(obj, cuts_key) is Array(items) &&
    (allow_whole || !items.is_empty()) else {
    raise Invalid("witness: missing nonempty cut list")
  }
  if !items.is_empty() && items.length() >= data.length() {
    raise Invalid("invalid cut count")
  }
  let cuts = items.map(x => exact_int(x, "invalid cut"))
  validate_cuts(data.length(), cuts, max_bytes~)
  { data, cuts, }
}

///|
/// Match the byte/cut sequences as interleaved tokens. The earliest match
/// leaves every later token at least as much remaining input as any other
/// choice. This checks reachability by deletions in linear time and O(1)
/// extra space; it cannot prove the authenticity of the original input.
fn reachable(a : Partition, b : Partition) -> Bool {
  let mut source = 0
  let mut next_a = 0
  let mut next_b = 0
  for i, byte in b.data {
    if next_b < b.cuts.length() && b.cuts[next_b] == i {
      while next_a < a.cuts.length() && a.cuts[next_a] < source {
        next_a += 1
      }
      if next_a == a.cuts.length() {
        return false
      }
      source = a.cuts[next_a]
      next_a += 1
      next_b += 1
    }
    while source < a.data.length() && a.data[source] != byte {
      source += 1
    }
    if source == a.data.length() {
      return false
    }
    source += 1
  }
  true
}

///|
/// Validate both schedules and their relationship before invoking an observer.
/// The optional domain is the caller's current eligibility policy, not code
/// supplied by the persisted record. Unknown descriptive fields are ignored.
pub fn verify_witness(
  raw : String,
  observe : (Bytes, Array[Int32]) -> Observation,
  domain? : (Bytes) -> Bool,
) -> Verification raise StreamError {
  start_verify(raw, domain?).run(observe)
}

///|
/// Validate a persisted witness before asking for either replay.
pub fn start_verify(
  raw : String,
  domain? : (Bytes) -> Bool,
) -> Step[Verification] raise StreamError {
  let obj = read_failure(raw, 1)
  let expected = read_signature(@probe.field(obj, "difference"))
  let a = read_partition(obj, "original", "originalCuts")
  let b = read_partition(obj, "bytes", "cuts")
  if !reachable(a, b) {
    raise Invalid("witness: unreachable reduction")
  }
  let same_bytes = a.data == b.data
  if domain is Some(ok) && (!ok(a.data) || (!same_bytes && !ok(b.data))) {
    raise Invalid("input outside replay domain")
  }
  sample_pair(a.data, a.cuts, first => {
    guard first is Some((control, actual)) else { raise Unstable }
    let original = difference(control, actual)
    if same_bytes && a.cuts == b.cuts {
      return finish(verdict(expected, original, original))
    }
    sample_pair(b.data, b.cuts, second => {
      guard second is Some((other_control, other_actual)) else {
        raise Unstable
      }
      if same_bytes && control != other_control {
        raise Unstable
      }
      finish(
        verdict(expected, original, difference(other_control, other_actual)),
      )
    })
  })
}

///|
fn verdict(
  expected : Difference,
  original : Difference?,
  reduced : Difference?,
) -> Verification {
  let status = if original is None && reduced is None {
    "PASS"
  } else if (original is Some(x) && x != expected) ||
    (reduced is Some(y) && y != expected) {
    "CHANGED"
  } else {
    "FAIL"
  }
  { status, expected, original, reduced, }
}

///|
pub fn Difference::to_json(self : Difference) -> Json {
  {
    "kind": self.kind,
    "event": self.event,
    "control": self.control,
    "observed": self.observed,
    "expectedItem": self.expected_item.map(Json::string).unwrap_or(Json::null()),
    "actualItem": self.actual_item.map(Json::string).unwrap_or(Json::null()),
  }
}

///|
pub fn Verification::to_json(self : Verification) -> Json {
  {
    "status": self.status,
    "expected": self.expected.to_json(),
    "original": self.original.map(d => d.to_json()).unwrap_or(Json::null()),
    "reduced": self.reduced.map(d => d.to_json()).unwrap_or(Json::null()),
  }
}

///|
fn read_failure(raw : String, version : Int32) -> Json raise StreamError {
  if raw.length() > 1048576 || @utf8.encode(raw).length() > 1048576 {
    raise Invalid("witness: exceeds 1 MiB")
  }
  let obj = @probe.parse_bounded_json(raw) catch {
    _ => raise Invalid("witness: malformed JSON")
  }
  if exact_int(@probe.field(obj, "format"), "witness: format") != version ||
    read_string(obj, "status") != "FAIL" {
    raise Invalid("witness: expected format \{version} failure")
  }
  obj
}
