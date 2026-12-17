///|
fn expected(_data : Bytes) -> @stream.Observation {
  { code: "OK", value: "", events: ["ready"], }
}

///|
fn valid(mode : String, b : Bytes) -> Bool {
  match mode {
    "u16" => b.length() % 2 == 0
    "u24" => b.length() % 3 == 0
    "utf8" =>
      try {
        ignore(@utf8.decode(b, ignore_bom=false))
        true
      } catch {
        _ => false
      }
    "bounded" => b.length() >= 2
    _ => true
  }
}

///|
fn loses(mode : String, b : Bytes, cuts : Array[Int32]) -> Bool {
  match mode {
    "marker" => b.find(b"A") is Some(_)
    "adjacent" => b.find(b"AB") is Some(_)
    "ab-pair" => b.find(b"AB") is Some(_) || b.find(b"AA") is Some(_)
    "first" => !cuts.is_empty() && cuts[0] == 1 && b.find(b"A") is Some(_)
    "split" => !cuts.is_empty() && b.find(b"AB") is Some(_)
    "first-chunk" => b.has_prefix(b"A") && (cuts.is_empty() || cuts[0] >= 2)
    "cuts-only" => cuts.length() != 1
    "two-or-empty" => b.length() != 1
    "ends" => b.has_prefix(b"A") && b.has_suffix(b"A")
    _ => true
  }
}

///|
/// Exercise the same deterministic disagreement at several budgets. Every
/// recorded failure must replay on both the original and reduced delivery.
fn witness(
  mode : String,
  data : Bytes,
  cuts : Array[Int32],
  budgets : Array[Int32],
) -> Json raise {
  let domain = fn(b : Bytes) { valid(mode, b) }
  let expected_in_domain = fn(b : Bytes) {
    if !valid(mode, b) {
      abort("reference called outside domain")
    }
    expected(b)
  }
  let spec = if mode == "cuts-only" {
    @stream.Reference::new(mode, expected_in_domain)
  } else {
    @stream.Reference::new(mode, expected_in_domain, domain~)
  }
  let see = fn(b : Bytes, c : Array[Int32]) -> @stream.Observation {
    if !valid(mode, b) {
      abort("observer called outside domain")
    }
    if loses(mode, b, c) {
      { code: "OK", value: "", events: [], }
    } else {
      expected(b)
    }
  }
  let broken = loses(mode, data, cuts)
  let output : Array[Json] = []
  for budget in budgets {
    let r = spec.compare(data, see, cuts~, shrink=budget)
    if r.attempts < 0 ||
      r.attempts > budget ||
      r.original != data ||
      r.original_cuts != cuts {
      abort("changed input or incorrect budget accounting")
    }
    let raw = r.to_json()
    if broken {
      if r.status != "FAIL" ||
        !valid(mode, r.data) ||
        !loses(mode, r.data, r.cuts) {
        abort("wrong failure")
      }
      guard r.difference is Some(d) &&
        d.kind == "EVENT_COUNT" &&
        d.event == 0 &&
        d.expected_item == Some("ready") &&
        d.actual_item is None else {
        abort("wrong signature")
      }
      let replay = spec.verify(raw.stringify(), see)
      if replay.status != "FAIL" ||
        replay.original != r.difference ||
        replay.reduced != r.difference {
        abort("replay failed")
      }
    } else if r.status != "PASS" ||
      r.difference is Some(_) ||
      r.attempts != 0 ||
      r.budget_hit ||
      r.data != data ||
      r.cuts != cuts {
      abort("wrong pass")
    }
    output.push([
      @utf8.decode(r.data),
      r.cuts,
      r.attempts,
      r.budget_hit,
      @probe.field(raw, "minimal"),
    ])
  }
  [mode, @utf8.decode(data), cuts, broken, Json::array(output)]
}

///|
fn masks(n : Int32) -> Array[Array[Int32]] {
  Array::makei(1 << (n - 1).max(0), mask => {
    let c = []
    for k in 1..<n {
      if (mask & (1 << (k - 1))) != 0 {
        c.push(k)
      }
    }
    c
  })
}

///|
fn run() -> Json raise {
  let budgets = [0, 1, 2, 4, 8, 16, 24, 128, 4096]
  let rows = []
  let modes = [
    "all", "marker", "adjacent", "ab-pair", "first", "split", "first-chunk", "cuts-only",
    "two-or-empty", "ends", "u16", "u24", "bounded",
  ]
  for n in 0..<6 {
    let plans = masks(n)
    for bits in 0..<(1 << n) {
      let b = Bytes::from_array(
        Array::makei(n, i => if ((bits >> i) & 1) == 0 { b'A' } else { b'B' }),
      )
      for cuts in plans {
        for mode in modes {
          if valid(mode, b) {
            rows.push(witness(mode, b, cuts, budgets))
          }
        }
      }
    }
  }
  for s in ["", "é", "雪", "🌙", "a雪", "雪é", "雪雪"] {
    let b = @utf8.encode(s)
    for cuts in masks(b.length()) {
      rows.push(witness("utf8", b, cuts, budgets))
    }
  }
  // Include the first size above the threshold and the budgets on either side.
  let boundary = []
  for size in 0..<14 {
    let n = if size == 0 { 0 } else { (size + 2) / 2 }
    let cuts = Array::makei(size - n, i => i + 1)
    let mode = if size == 0 {
      "all"
    } else if size < 3 {
      "marker"
    } else {
      "split"
    }
    let limit = ((1 << size) - 1).max(1).min(4096)
    boundary.push(
      witness(mode, b"ABAAAAA"[:n].to_owned(), cuts, [limit - 1, limit]),
    )
  }
  {
    "budgets": budgets,
    "rows": Json::array(rows),
    "boundary": Json::array(boundary),
  }
}

///|
fn main {
  try run() catch {
    err => abort("\{err}")
  } noraise {
    rows => println(rows.stringify())
  }
}
