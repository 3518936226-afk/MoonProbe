///|
fn snapshot(data : Bytes, cuts : Array[Int32]) -> Json raise {
  let result = capture(data, cuts, check_close=true)
  if result.code != "OK" {
    abort("unexpected parser error: \{result.code}")
  }
  let events = []
  for row in result.events {
    events.push(@json.parse(row))
  }
  [Json::array(events), @json.parse(result.value)]
}

///|
/// Endpoints are compared at identical byte lengths, including empty input
/// and the complete stream. Each prefix is terminated independently.
fn record(name : String, data : Bytes) -> Json raise {
  let whole = []
  let bytewise = []
  for n in 0..<(data.length() + 1) {
    let prefix = data[:n].to_owned()
    whole.push(snapshot(prefix, []))
    let cuts = Array::makei((n - 1).max(0), i => i + 1)
    bytewise.push(snapshot(prefix, cuts))
  }
  {
    "name": name,
    "input": @base64.encode(data),
    "whole": Json::array(whole),
    "bytewise": Json::array(bytewise),
  }
}

///|
fn extra_states() -> Array[(String, Bytes)] {
  [
    (
      "retry-persist", b"retry:34\r\nid:Z\r\n\r\ndata:x\r\n\r\ndata:second\r\n\r\n",
    ),
    ("retry-cap", b"retry:030\nretry:3x\nretry:\nretry:4000000\ndata:cap\n\n"),
    ("reset-type", b"event:unused\n\n:ignored\rdata\n\ndata:x\ndata:y\r\n\r\n"),
  ]
}
