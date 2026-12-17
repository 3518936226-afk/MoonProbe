///|
/// Focus on ONE root string. Merge all adjacent deltas for that path and
/// retain the outer span. A completed value must follow, never precede them.
fn inspect_prefix(
  data : Bytes,
  cuts : Array[Int32],
) -> @stream.Observation raise {
  let p = @moonstream.Parser::new()
  let view = @preview.Preview::new()
  let all = []
  for bytes in @stream.chunks(data, cuts) {
    let batch = p.feed(bytes)
    view.apply_all(batch)
    all.append(batch)
  }
  let (tail, finish) = p.finish()
  view.apply_all(tail)
  all.append(tail)
  let mut start = -1
  let mut stop = -1
  let mut text = ""
  let mut leaf = None
  for e in all {
    assert_true(e.path() == @moonstream.Path::root())
    match e {
      StringDelta(text=delta, span~, ..) => {
        assert_true(leaf is None)
        if start < 0 {
          start = span.start
        }
        stop = span.end
        text += delta
      }
      ValueComplete(value=String(s), ..) => {
        assert_true(leaf is None)
        leaf = Some(s)
      }
      _ => fail("expected a single root string")
    }
  }
  let events = []
  if start >= 0 {
    let row : Json = { "text": text, "start": start, "end": stop }
    events.push(row.stringify())
  }
  let state = view.lookup(@moonstream.Path::root())
  let code = match finish {
    Completed(_) => {
      guard leaf is Some(v) else { fail("missing committed string") }
      assert_true(text == v)
      assert_true(state == @preview.Complete(value=@moonstream.String(v)))
      assert_true(@json.parse(@utf8.decode(data)) == Json::string(v))
      events.push(v)
      "Completed"
    }
    Incomplete(pos~, ..) => {
      assert_true(pos == data.length() && leaf is None)
      "Incomplete"
    }
    Aborted(..) => fail("unexpected abort")
  }
  { code, value: @json.to_json(state).stringify(), events, }
}

///|
fn observe(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  inspect_prefix(data, cuts) catch {
    e => abort(e.to_string())
  }
}

///|
/// Restrict byte edits to prefixes that can be completed with one of a
/// small set of suffixes. The corpus is one quoted BMP escape. This domain
/// does not know the expected delta, the split, or the affected prefix length.
fn eligible(data : Bytes) -> Bool {
  let s = @utf8.decode(data) catch { _ => return false }
  for suffix in ["", "\"", "n\"", "0\"", "00\"", "000\"", "0000\""] {
    let parsed = @json.parse(s + suffix) catch { _ => continue }
    if parsed is String(_) {
      return true
    }
  }
  false
}

///|
fn run() -> Json raise {
  let doc = b"\"a\\u1234\""
  let prefix_rows = []
  for n = 2; n <= doc.length(); n = n + 1 {
    let input = doc[0:n].to_owned()
    let r = @stream.check(input, observe, limit=8192)
    let row : Json = { "length": n, "outcome": r.status, "checked": r.checked }
    prefix_rows.push(row)
  }
  let complete = @stream.check(doc, observe, limit=8192)
  let scan = @stream.check_prefixes(doc, observe, limit=128, domain=eligible)
  assert_true(scan.eligible == 8 && scan.status == "FAIL" && scan.visited == 3)
  guard scan.finding is Some(w) else { fail("no divergent prefix found") }
  assert_true(w.original.length() == 7)
  let verified = @stream.verify_witness(
    w.to_json().stringify(),
    observe,
    domain=eligible,
  )
  assert_true(
    complete.exhaustive && complete.status == "PASS" && complete.checked == 255,
  )
  assert_true(w.status == "FAIL" && w.data == b"\"a\\" && w.cuts == [2])
  assert_true(
    verified.status == "FAIL" && verified.original == verified.reduced,
  )
  assert_true(
    verified.expected.kind == "EVENT_COUNT" && verified.expected.event == 0,
  )
  let schedules = []
  for cuts in [[], [1], [2], [1, 2]] {
    let r = inspect_prefix(w.data, cuts)
    let row : Json = {
      "cuts": cuts,
      "finish": r.code,
      "preview": @json.parse(r.value),
      "events": r.events.map(s => @json.parse(s) catch { _ => Json::string(s) }),
    }
    schedules.push(row)
  }
  {
    "prefixes": prefix_rows,
    "scan": scan.to_json(),
    "witness": w.to_json(),
    "verified": verified.to_json(),
    "schedules": schedules,
    "complete": complete.status,
    "completeNonempty": complete.checked,
    "completeExhaustive": complete.exhaustive,
  }
}

///|
fn main {
  try run() catch {
    e => abort(e.to_string())
  } noraise {
    r => println(r.stringify())
  }
}
