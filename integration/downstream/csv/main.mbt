///|
/// Respect the caller's destination size and never return a false EOF.
/// A short read ends at the next scheduled byte position.
priv struct Scheduled {
  data : Bytes
  cuts : Array[Int32]
}

///|
impl @slice.ByteSource for Scheduled with fn length(self) {
  self.data.length().to_int64()
}

///|
impl @slice.ByteSource for Scheduled with fn read_at(self, off, dst) {
  let start = off.to_int()
  if start >= self.data.length() || dst.is_empty() {
    return 0
  }
  let mut end = self.data.length().min(start + dst.length())
  for stop in self.cuts {
    if stop > start {
      end = end.min(stop)
      break
    }
  }
  dst.copy_from(self.data[start:end])
  end - start
}

///|
fn read_all(
  source : &@slice.ByteSource,
  size : Int32,
  dialect : @csv.Dialect,
  inspect_header : Bool,
) -> @stream.Observation {
  let events = []
  let outcome = try {
    let reader = @csv.SourceReader::from_source(
      source,
      dialect~,
      chunk_size=size,
    )
    if inspect_header {
      match reader.headers() {
        Some(h) =>
          events.push(
            "header/" + ToJson::to_json(h.fields().to_owned()).stringify(),
          )
        None => events.push("no-header")
      }
    }
    while reader.next_byte_record() is Some(row) {
      let parts = row.to_array().map(x => @base64.encode(x))
      events.push("row/\{row.line()}/" + ToJson::to_json(parts).stringify())
    }
    "EOF"
  } catch {
    e => Show::to_string(e)
  }
  { code: outcome, events, value: "", }
}

///|
fn allowed(data : Bytes) -> Bool {
  data.length() >= 2
}

///|
fn probe(name : String, data : Bytes, dialect : @csv.Dialect) -> Unit raise {
  let observe = fn(bytes : Bytes, cuts : Array[Int32]) {
    let scheduled : Scheduled = { data: bytes, cuts, }
    read_all(scheduled, 64, dialect, dialect.has_header)
  }
  let report = @stream.check(
    data,
    observe,
    domain=allowed,
    shrink=256,
    limit=8192,
  )
  let samples = []
  for size in 1..<(data.length() + 1) {
    let outcome = read_all(
      @slice.BytesSource::of(data[:]),
      size,
      dialect,
      dialect.has_header,
    )
    let result : Json = {
      "chunk": size,
      "events": outcome.events,
      "status": outcome.code,
    }
    samples.push(result)
  }
  let row : Json = {
    "case": name,
    "bytes": data.length(),
    "report": report.to_json(),
    "fixedSizes": samples,
  }
  println(row.stringify())
}

///|
fn main {
  let csv = @csv.Dialect::csv()
  let plain = { ..csv, has_header: false, }
  probe("quote", b"a\nb\"x,ignored\n", plain)
  probe("reduced", b"a\nb\"", plain)
  probe("two", b"a\nb\nc\"", plain)
  probe("header", b"h\nx\"", csv)
  probe("arity", b"h\nx\na,b\n", csv)
  probe("limit", b"a\n1234", { ..plain, max_field_bytes: 3, })
  probe("eof", b"a\n\"unfinished", plain)
  probe("embedded", b"h\r\n\"x\ny\"\r\nz", csv)
  probe("bytes", b"\xff\n0\n", plain)
  probe("no-rows", b"x\"", plain)
}
