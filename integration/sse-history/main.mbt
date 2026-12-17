///|
/// This adapter exercises the public typed endpoint, including its stream
/// decoder. Only the in-memory backend and the input schedule belong to us.
fn observe(
  data : Bytes,
  cuts : Array[Int32],
  text : Bool,
) -> @stream.Observation {
  let chunks = @stream.chunks(data, cuts) catch { _ => abort("bad plan") }
  let body = @model.BytesStream::new(chunks)
  let backend = @client.from_fn((_, _) => {
    @model.Response::new(
      200,
      headers=@model.Headers::of([("content-type", "text/event-stream")]),
      body=Stream(body, length=None),
    )
  })
  let client = @client.Client::new(
    backend,
    @fake.FakeClock::new(),
    base_url="http://local",
  )
  let route = @endpoint.endpoint.get("/events")
  let events = []
  @testing.run_sync(async fn() {
    if text {
      let ep = route.output(@endpoint.sse_out(@schema.jstring))
      ep.call_with(client, (), (), async fn(stream) {
        stream.each(async fn(value) { events.push(value) })
      })
    } else {
      let ep = route.output(@endpoint.sse_out(@schema.jint))
      ep.call_with(client, (), (), async fn(stream) {
        stream.each(async fn(value) { events.push(value.to_string()) })
      })
    }
  }) catch {
    e => abort("unexpected stream error: \{e}")
  }
  if body.reads() != chunks.length() + 1 || !body.is_closed() {
    abort("the client did not drain and close the supplied chunks")
  }
  { code: "OK", value: "", events, }
}

///|
/// A single integer event, optionally surrounded by comment lines. The
/// expected application value is the same for every allowed byte string.
fn one_integer(data : Bytes) -> Bool {
  let text = @utf8.decode(data, ignore_bom=false) catch { _ => return false }
  guard text.strip_suffix("\n\n") is Some(block) else { return false }
  let mut count = 0
  for line in block.split("\n") {
    if line.has_prefix(":") {
      continue
    }
    guard line.strip_prefix("data:") is Some(value) &&
      (value == "1" || value == " 1") else {
      return false
    }
    count += 1
  }
  count == 1
}

///|
fn run() -> Json raise {
  let name = @env.get_env_var("MOONPROBE_SSE_CASE").unwrap_or("")
  guard name == "utf8" || name == "fields" else {
    abort("use scripts/sse-history.py")
  }
  let text = name == "utf8"
  let input = if text {
    @utf8.encode("data: \"é\"\n\n")
  } else {
    b":\ndata:1\n\n"
  }
  let cuts = if text { [8] } else { [2, 8] }
  let expected = fn(_ : Bytes) -> @stream.Observation {
    { code: "OK", value: "", events: [if text { "é" } else { "1" }], }
  }
  let model = if text {
    @stream.Reference::new("sse-string/1", expected)
  } else {
    @stream.Reference::new("sse-integer/1", expected, domain=one_integer)
  }
  let read = fn(b, c) { observe(b, c, text) }
  let chunks = @stream.check(input, read, limit=4096, shrink=0)
  let result = model.compare(input, read, cuts~, shrink=4096)
  let record = match @env.get_env_var("MOONPROBE_SSE_RECORD") {
    Some(old) => old
    None => {
      guard result.status == "FAIL" else { abort("missing historical witness") }
      result.to_json().stringify()
    }
  }
  let verified = model.verify(record, read)
  let smaller = if text { input } else { b"data:1\n\n" }
  {
    "case": name,
    "partition": chunks.status,
    "checked": chunks.checked,
    "exhaustive": chunks.exhaustive,
    "whole": read(input, []).events,
    "selected": read(input, cuts).events,
    "reduced": read(smaller, if text { cuts } else { [] }).events,
    "comparison": result.to_json(),
    "replay": verified.status,
    "originalDiff": verified.original is Some(_),
    "reducedDiff": verified.reduced is Some(_),
  }
}

///|
fn main {
  try run() catch {
    e => abort("\{e}")
  } noraise {
    row => println(row.stringify())
  }
}
