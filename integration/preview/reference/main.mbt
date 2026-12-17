///|
fn observe(
  label : String,
  bytes : Bytes,
  cuts : Array[Int32],
  path : @moonstream.Path,
) -> Json raise {
  let p = @moonstream.Parser::new()
  let all = []
  let preview = @preview.Preview::new()
  let mut at = 0
  for stop in cuts {
    all.append(p.feed(bytes[at:stop].to_owned()))
    at = stop
  }
  all.append(p.feed(bytes[at:].to_owned()))
  let (tail, result) = p.finish()
  all.append(tail)
  preview.apply_all(all)
  let mut text = ""
  let mut leaves = 0
  for event in all {
    match event {
      StringDelta(text=delta, ..) => text += delta
      ValueComplete(..) => leaves += 1
      _ => ()
    }
  }
  {
    "sample": @json.to_json(label),
    "cuts": @json.to_json(cuts),
    "result": @json.to_json(result),
    "text": @json.to_json(text),
    "preview": @json.to_json(preview.lookup(path)),
    "events": @json.to_json(all),
    "leaves": @json.to_json(leaves),
  }
}

///|
fn run() -> Unit raise {
  let root = @moonstream.Path::root()
  let child = root.child_key("a")
  for
    ex in [
      ("root-backslash", b"\"a\\", root),
      ("root-hex", b"\"a\\u12", root),
      ("root-surrogate", b"\"a\\uD834\\uDD", root),
      ("root-complete", b"\"a\\n\"", root),
      ("root-hex-complete", b"\"a\\u1234\"", root),
      ("root-surrogate-complete", b"\"a\\uD834\\uDD1E\"", root),
      ("object-backslash", b"{\"a\":\"x\\", child),
      ("object-complete", b"{\"a\":\"x\\n\"}", child),
      ("plain-incomplete", b"\"a", root),
      ("plain-complete", b"\"a\"", root),
    ] {
    let source = ex.1
    for mask in 0..<(1 << (source.length() - 1)) {
      let cuts = []
      for k in 1..<source.length() {
        if (mask & (1 << (k - 1))) != 0 {
          cuts.push(k)
        }
      }
      println(observe(ex.0, source, cuts, ex.2).stringify())
    }
  }
}

///|
fn main {
  run() catch {
    e => abort(e.to_string())
  }
}
