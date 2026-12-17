///|
fn sample(
  data : String,
  name~ : String = "message",
  id? : String,
  retry? : Int32,
) -> String {
  encode({ event: name, data, id, retry, })
}

///|
fn run() -> Json raise {
  let cases : Array[(String, Bytes, Array[String], String?, Int32?)] = [
    (
      "leading-bom",
      @utf8.encode("\u{FEFF}data:first\n\ndata:尾\n\n"),
      [sample("first"), sample("尾")],
      None,
      None,
    ),
    (
      "double-bom",
      @utf8.encode("\u{FEFF}\u{FEFF}data:skip\n\ndata:ok\n\n"),
      [sample("ok")],
      None,
      None,
    ),
    (
      "utf8-crlf",
      @utf8.encode("data: 雪🌙\r\n\r\n"),
      [sample("雪🌙")],
      None,
      None,
    ),
    (
      "fields",
      b":ping\nid: 7\nevent: tip\ndata: one\ndata: two\n\ndata:\n\n",
      [sample("one\ntwo", name="tip", id="7"), sample("", id="7")],
      Some("7"),
      None,
    ),
    (
      "mixed-lines",
      b"data:one\rdata\ndata:two\r\n\r",
      [sample("one\n\ntwo")],
      None,
      None,
    ),
    (
      "retry",
      b"retry: 0011\nretry: 3x\ndata:ok\n\n",
      [sample("ok", retry=11)],
      None,
      Some(11),
    ),
    (
      "no-blank",
      b"id:A\n\nid:B\nretry:20\ndata:pending\n",
      [],
      Some("A"),
      Some(20),
    ),
    ("reset", b"id:A\n\nid\n\ndata:z\n\n", [sample("z", id="")], Some(""), None),
    (
      "nul-id",
      b"id:A\n\nid:x\x00y\ndata:y\n\n",
      [sample("y", id="A")],
      Some("A"),
      None,
    ),
    ("invalid-utf8", b"data:x\xe2\x82\n\n", [sample("x\u{FFFD}")], None, None),
  ]
  let mut plans = 0
  let mut prefixes = 0
  let mut endpoints = 0
  let mut pairs = 0
  let rows : Array[Json] = []
  let traces = []
  for row in cases {
    let (name, data, events, id, retry) = row
    traces.push(record(name, data))
    let batch = observe(data, [])
    if batch.code != "OK" ||
      batch.events != events ||
      batch.value != state(id, retry) {
      abort(
        "expected mismatch \{name}: \{Json::array(batch.events.map(s => Json::string(s))).stringify()} \{batch.value}",
      )
    }
    if name == "leading-bom" && @stream.replay(data, [1], observe) is Some(_) {
      abort("leading BOM failed")
    }
    let report = @stream.check(
      data,
      observe,
      seed=20261213,
      pairwise=true,
      limit=1536,
    )
    let pref = @stream.check_prefixes(
      data,
      observe,
      seed=20261213,
      pairwise=true,
      limit=256,
    )
    if report.status != "PASS" || pref.status != "PASS" {
      abort(
        "\{name} \{report.to_json().stringify()} \{pref.to_json().stringify()}",
      )
    }
    plans += report.checked
    prefixes += pref.checked
    endpoints += pref.visited
    if report.pairwise_complete {
      pairs += 1
    }
    rows.push({
      "name": name,
      "bytes": data.length(),
      "checked": report.checked,
      "allPairs": report.pairwise_complete,
      "prefixes": pref.checked,
      "endpoints": pref.visited,
    })
  }
  for item in extra_states() {
    let (name, bytes) = item
    traces.push(record(name, bytes))
  }
  {
    "status": "PASS",
    "traces": Json::array(traces),
    "cases": cases.length(),
    "checked": plans,
    "endpoints": endpoints,
    "prefixes": prefixes,
    "allPairs": pairs,
    "rows": Json::array(rows),
  }
}

///|
fn main {
  try run() catch {
    e => abort("SSE failed: \{e}")
  } noraise {
    r => println(r.stringify())
  }
}
