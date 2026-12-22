///|
/// This adapter belongs to the caller. The library has no moonvar dependency.
priv struct ScriptedSource {
  inner : &@slice.ByteSource
  plan : @stream.PartialRead[@slice.Refused]
}

///|
impl @slice.ByteSource for ScriptedSource with fn length(self) {
  self.inner.length()
}

///|
impl @slice.ByteSource for ScriptedSource with fn read_at(self, off, dst) {
  self.plan.read(dst.length(), n => self.inner.read_at(off, dst.sub(0, end=n)))
}

///|
test "moonvar fills a destination across short reads and reports real EOF" {
  let src : ScriptedSource = {
    inner: @slice.BytesSource::of(b"abcdef"[:]),
    plan: @stream.PartialRead::new([Limited(2), Limited(1), Unlimited]),
  }
  assert_eq(@slice.read_bytes_at(src, 1L, 5), b"bcdef")
  assert_eq(src.plan.remaining(), 0)
  try {
    ignore(@slice.read_bytes_at(src, 4L, 3))
    fail("expected a real EOF after two bytes")
  } catch {
    @slice.Truncated(offset=6L, need=3, avail=2) => ()
    e => raise e
  }
}

///|
test "mooncsv keeps row one before a scripted source error and resumes at row two" {
  let fault = @slice.Truncated(offset=2L, need=2, avail=0)
  let src : ScriptedSource = {
    inner: @slice.BytesSource::of(b"a\nb\n"[:]),
    plan: @stream.PartialRead::new([Limited(2), Err(fault)]),
  }
  let reader = @csv.SourceReader::from_source(
    src,
    dialect={ ..@csv.Dialect::csv(), has_header: false, },
    chunk_size=4,
  )
  assert_eq(reader.next_record().unwrap().fields(), ["a"][:])
  assert_eq(src.plan.remaining(), 1)
  try {
    ignore(reader.next_record())
    fail("expected a source error on read two")
  } catch {
    @csv.InvalidDialect(msg) =>
      assert_eq(msg, "byte source read failed: \{fault}")
    e => raise e
  }
  assert_eq(src.plan.remaining(), 0)
  // This retry is explicit. The script neither retries nor advances a cursor.
  assert_eq(reader.next_record().unwrap().fields(), ["b"][:])
  assert_true(reader.next_record() is None)
}

///|
/// Fix the failure at the same byte position while changing the number of
/// calls. A failure tied to "read #2" would move when a cut is deleted.
test "all eight partitions deliver both rows before the same I/O failure" {
  let prefix = b"a\nb\n"
  let source = @slice.BytesSource::of((prefix + b"c\n")[:])
  let fault = @slice.Truncated(offset=4L, need=2, avail=0)
  let error = @csv.InvalidDialect("byte source read failed: \{fault}")
  @stream.assert_chunks(
    prefix,
    parts => {
      let ops : Array[@stream.PartialOp[@slice.Refused]] = parts.map(p => {
        @stream.Limited(p.length())
      })
      ops.push(Err(fault))
      let src : ScriptedSource = {
        inner: source,
        plan: @stream.PartialRead::new(ops),
      }
      let got = read_all(
        src,
        4,
        { ..@csv.Dialect::csv(), has_header: false, },
        false,
      )
      assert_eq(src.plan.remaining(), 0)
      got
    },
    expected={
      code: Show::to_string(error),
      value: "",
      events: ["row/1/[\"YQ==\"]", "row/2/[\"Yg==\"]"],
    },
    exhaustive=true,
  )
}
