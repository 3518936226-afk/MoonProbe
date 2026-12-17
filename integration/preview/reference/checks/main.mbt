///|
fn report(tag : String, b : Bytes, cuts : Array[Int32]) -> Unit raise {
  let p = @moonstream.Parser::new()
  let preview = @preview.Preview::new()
  let events = []
  let mut start = 0
  for i = 0; i <= cuts.length(); i = i + 1 {
    let end = if i == cuts.length() { b.length() } else { cuts[i] }
    events.append(p.feed(b[start:end].to_owned()))
    guard p.feed(b"").is_empty() else { fail("empty feed emitted events") }
    start = end
  }
  let outcome = try p.finish() catch {
    e => @json.to_json(e)
  } noraise {
    result => {
      events.append(result.0)
      @json.to_json(result.1)
    }
  }
  preview.apply_all(events)
  let root = @moonstream.Path::root()
  let result : Json = {
    "sample": @json.to_json(tag),
    "cuts": @json.to_json(cuts),
    "events": @json.to_json(events),
    "root": @json.to_json(preview.lookup(root)),
    "child": @json.to_json(preview.lookup(root.child_key("a"))),
    "result": outcome,
  }
  println(result.stringify())
}

///|
fn run() -> Unit raise {
  for ex in [
    ("utf-first", b"\"a\xe9"),
    ("utf-second", b"\"a\xe9\x9b"),
    ("utf-only", b"\"\xe9\x9b"),
    ("utf-key", b"{\"a\xe9\x9b"),
    ("utf-complete", b"\"a雪\""),
    ("utf-slash", b"\"a雪\\"),
    ("utf-after-escape", b"\"\\n\xe9"),
    ("utf-after-escape-fixed", b"\"\\n雪\""),
    ("utf-four", b"\"a\xf0\x9f\x98"),
    ("utf-four-complete", b"\"a😀\""),
    ("key-slash", b"{\"a\\"),
    ("key-hex", b"{\"a\\u12"),
    ("key-complete", b"{\"\\u0061\":\"y\"}"),
    ("value-hex", b"{\"a\":\"y\\u12"),
    ("value-slash-first", b"{\"a\":\"\\"),
    ("root-slash-first", b"\"\\"),
    ("empty", b"\"\""),
    ("after-escape", b"\"\\u0061\\"),
    ("after-pair", b"\"\\uD834\\uDD1E\\"),
  ] {
    let b = ex.1
    for mask in 0..<(1 << (b.length() - 1)) {
      let plan = []
      for i in 1..<b.length() {
        if (mask & (1 << (i - 1))) != 0 {
          plan.push(i)
        }
      }
      report(ex.0, b, plan)
    }
  }
}

///|
fn main {
  run() catch { e => abort(e.to_string()) }
}
