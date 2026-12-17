///|
fn optional_id(id : String?) -> Json {
  match id {
    None => Json::null()
    Some(text) => Json::string(text)
  }
}

///|
fn millis(n : Int32?) -> Json {
  match n {
    None => Json::null()
    Some(ms) => Json::number(ms.to_double())
  }
}

///|
fn encode(e : @sse.SseEvent) -> String {
  let row : Json = [e.event, e.data, optional_id(e.id), millis(e.retry)]
  row.stringify()
}

///|
fn state(id : String?, retry : Int32?) -> String {
  let row : Json = [optional_id(id), millis(retry)]
  row.stringify()
}

///|
/// Fresh transport-free parser. Observe only stable event order and resume
/// state. An empty event ID resets a prior ID and differs from no ID yet.
fn observe(data : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  capture(data, cuts)
}

///|
fn capture(
  data : Bytes,
  cuts : Array[Int32],
  check_close~ : Bool = false,
) -> @stream.Observation {
  let parser = @sse.SseParser::new()
  let events = []
  let parts = @stream.chunks(data, cuts) catch { _ => abort("invalid plan") }
  for part in parts {
    let batch = parser.feed(part[:]) catch {
      _ => return { code: "FEED_ERROR", value: "", events, }
    }
    for event in batch {
      events.push(encode(event))
    }
  }
  let id = parser.last_event_id()
  let retry = parser.reconnection_ms()
  let tail = parser.finish() catch {
    _ => return { code: "FINISH_ERROR", value: "", events, }
  }
  for event in tail {
    events.push(encode(event))
  }
  let value = state(parser.last_event_id(), parser.reconnection_ms())
  if check_close {
    if !tail.is_empty() || value != state(id, retry) {
      abort("finish changed delivered events or resume state")
    }
    let repeated = parser.finish() catch { _ => abort("second finish failed") }
    let extra = parser.feed(b"retry:0\nid:changed\ndata:changed\n\n"[:]) catch {
      _ => abort("post-finish feed failed")
    }
    if !repeated.is_empty() ||
      !extra.is_empty() ||
      parser.last_event_id() != id ||
      parser.reconnection_ms() != retry {
      abort("closed parser changed")
    }
  }
  { code: "OK", value, events, }
}
