///|
/// Array indices are numbers, object keys are strings. The JSON framing keeps
/// a literal key "a.b" distinct from ["a","b"] and key "0" distinct from [0].
fn leaf(path : Array[Json], token : String) -> String {
  Json::array([Json::array(path), Json::string(token)]).stringify()
}

///|
/// Independent reference: walk the core JSON tree in input order. Keep the
/// original number spelling instead of converting large integers to Double.
fn reference(value : Json, path : Array[Json], into : Array[String]) -> Unit {
  match value {
    Object(fields) =>
      for key, child in fields {
        path.push(Json::string(key))
        reference(child, path, into)
        ignore(path.pop())
      }
    Array(items) =>
      for index, child in items {
        path.push(@json.to_json(index))
        reference(child, path, into)
        ignore(path.pop())
      }
    Number(_, repr=Some(token)) => into.push(leaf(path, token))
    Number(_, repr=None) =>
      abort("core JSON did not retain the number spelling")
    _ => into.push(leaf(path, value.stringify()))
  }
}

///|
/// Exclude StringDelta (delivery depends on feed boundaries). finish() can
/// return a final ValueComplete, notably when a root number ends at EOF.
fn collect(batch : Array[@moonstream.Event], into : Array[String]) -> Unit {
  for event in batch {
    if event is ValueComplete(path~, value~, ..) {
      let parts : Array[Json] = path.segments.map(fn(segment) {
        match segment {
          Key(k) => Json::string(k)
          Index(i) => @json.to_json(i)
        }
      })
      let token = match value {
        Null => "null"
        Bool(b) => b.to_string()
        String(s) => Json::string(s).stringify()
        Number(n) => n.lexeme()
      }
      into.push(leaf(parts, token))
    }
  }
}

///|
fn parse_chunks(
  parts : Array[Bytes],
) -> @stream.Observation raise @moonstream.ParseError {
  let parser = @moonstream.Parser::new()
  let events = []
  for part in parts {
    collect(parser.feed(part), events)
  }
  let (tail, result) = parser.finish()
  collect(tail, events)
  match result {
    Completed(doc) =>
      {
        code: "complete",
        value: document(doc.byte_length(), doc.to_string()),
        events,
      }
    Incomplete(..) =>
      { code: "incomplete", value: @json.to_json(result).stringify(), events, }
    Aborted(..) => abort("unexpected abort on normal end-of-stream")
  }
}

///|
fn document(length : Int32, text : String) -> String {
  Json::array([@json.to_json(length), Json::string(text)]).stringify()
}

///|
fn observe(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  let parts = @stream.chunks(data, cuts) catch {
    _ => abort("invalid cut from schedule")
  }
  parse_chunks(parts) catch {
    // A throwing feed does not return a batch. Depending on the cuts, an
    // earlier leaf may or may not have been delivered before the error.
    // Compare the full typed diagnostic, never a partial delivery count.
    err =>
      { code: "invalid", value: @json.to_json(err).stringify(), events: [], }
  }
}

///|
fn core(data : Bytes) -> Json? {
  let text = @utf8.decode(data) catch { _ => return None }
  Some(@json.parse(text, reject_duplicate_keys=true, preserve_number_repr=true)) catch {
    _ => None
  }
}

///|
/// One real ToolSpec, matching examples/echo.json. A negative schema case is
/// still legal JSON: it must parse even when the resulting value violates the
/// tool's input contract.
fn generated() -> Array[Bytes] raise {
  let spec = @probe.load_spec({
    "name": "echo",
    "adapter_id": "echo",
    "input_schema": {
      "type": "object",
      "properties": {
        "message": { "type": "string", "minLength": 1, "maxLength": 12 },
      },
      "required": ["message"],
      "additionalProperties": false,
    },
  })
  let cases = @probe.generate(spec, 20261213, 16)
  assert_true(cases.length() == 16)
  cases.map(fn(c) { @utf8.encode(@probe.canonical(c.args)) })
}

///|
/// Positive control injected in THIS adapter only. Lose the final leaf when
/// the bytes of 雪 are delivered in three separate chunks. Keep the returned
/// document intact so a detector comparing only final values would miss it.
fn drop_leaf_control() -> Json raise {
  let data = b"[\"雪\",1]"
  let faulty = fn(input : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    let result = observe(input, cuts)
    if cuts.contains(3) && cuts.contains(4) {
      ignore(result.events.pop())
    }
    result
  }
  let found = @stream.check(data, faulty, seed=20261213, limit=96, shrink=64)
  assert_true(found.status == "FAIL" && found.cuts == [3, 4])
  guard @stream.replay(data, found.cuts, faulty) is Some(diff) else {
    fail("injected missing leaf did not reproduce")
  }
  assert_true(diff.kind == "EVENT_COUNT" && diff.event == 1)
  {
    "kind": Json::string(diff.kind),
    "event": @json.to_json(diff.event),
    "cuts": @json.to_json(found.cuts),
  }
}

///|
fn run() -> Json raise {
  let samples : Array[(Bytes, String)] = [
    (b"\"simple text\"", "complete"),
    (b"-1.205e+07", "complete"),
    (b" [-0,0.00,9007199254740993] ", "complete"),
    (b"{\"城市\":\"广州🎑\",\"escaped\":\"\\uD83C\\uDF11\"}", "complete"),
    (
      b"{\"a.b\":1,\"a\":{\"b\":true},\"0\":null,\"items\":[[],{},false,\"x\\ny\"]}",
      "complete",
    ),
    (b"{\"a\":[1,\"x", "incomplete"),
    (b"1e+", "incomplete"),
    (b"{\"a\":1,\"a\":2}", "invalid"),
    (b"[1,]", "invalid"),
    (b"true false", "invalid"),
    (b"\"\\q\"", "invalid"),
    (b"\"\xe2\x28\xa1\"", "invalid"),
  ]
  let inputs = generated()
  for data in inputs {
    samples.push((data, "complete"))
  }
  let mut checked = 0
  let mut covered = 0
  let mut accepted = 0
  let mut leaves = 0
  for i, sample in samples {
    let (data, expected) = sample
    let base = observe(data, [])
    guard base.code == expected else {
      fail("sample \{i}: expected \{expected}, got \{base.code} \{base.value}")
    }
    match core(data) {
      Some(tree) => {
        let events = []
        reference(tree, [], events)
        guard base.code == "complete" &&
          base.value == document(data.length(), @utf8.decode(data)) &&
          base.events == events else {
          fail(
            "sample \{i}: MoonStream document or leaves disagree with core JSON",
          )
        }
        accepted += 1
        leaves += events.length()
      }
      None =>
        if base.code == "complete" {
          fail("sample \{i}: core rejects a completed MoonStream document")
        }
    }
    let report = @stream.check(data, observe, seed=20261213, limit=96)
    guard report.status == "PASS" && report.checked > 0 else {
      fail("sample \{i}: \{report.status} after \{report.checked} schedules")
    }
    checked += report.checked
    covered += report.covered
  }
  assert_true(accepted > 0 && accepted < samples.length())
  assert_true(checked > 0 && covered > 0 && leaves > 0)
  {
    "consumer": "trail-it/moonstream@0.1.1",
    "seed": 20261213,
    "cases": @json.to_json(samples.length()),
    "generated": @json.to_json(inputs.length()),
    "accepted": @json.to_json(accepted),
    "rejected": @json.to_json(samples.length() - accepted),
    "leaves": @json.to_json(leaves),
    "checked": @json.to_json(checked),
    "covered": @json.to_json(covered),
    "injected": drop_leaf_control(),
    "status": "PASS",
  }
}

///|
fn main {
  try run() catch {
    err => abort("MoonStream integration failed: \{err}")
  } noraise {
    summary => println(summary.stringify())
  }
}
