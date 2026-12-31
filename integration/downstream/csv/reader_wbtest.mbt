///|
/// The same adapter works for an ordinary source, short reads and segments.
fn check_source(src : &@slice.ByteSource, expected : Bytes) -> Unit raise {
  @stream.test_reader(
    (off, dst) => src.read_at(off.to_int64(), @slice.MutByteSlice::of(dst)),
    expected~,
  )
}

///|
test "moonvar byte sources allow positive short reads and return zero at EOF" {
  let data = b"\x00abc\xff"
  let src = @slice.BytesSource::of(data[:])
  check_source(src, data)
  let limited : ScriptedSource = {
    inner: src,
    plan: @stream.PartialRead::new([Unlimited, Unlimited, Limited(1)]),
  }
  check_source(limited, data)
  assert_eq(limited.plan.remaining(), 0)
}

///|
test "mooncsv delivers quoted fields before positional probes on the same source" {
  // Each refill starts on a segment boundary. Positional probes must also
  // work inside a segment, even after the parser has reached EOF.
  let src = @slice.SegmentedSource::of([
    b"id,n"[:],
    b""[:],
    b"ame\n"[:],
    b"1,\"a"[:],
    b",b\"\n"[:],
    b"2,c"[:],
  ])
  let reader = @csv.SourceReader::from_source(src, chunk_size=4)
  assert_eq(reader.headers().unwrap().fields(), ["id", "name"][:])
  assert_eq(reader.next_record().unwrap().fields(), ["1", "a,b"][:])
  assert_eq(reader.next_record().unwrap().fields(), ["2", "c"][:])
  assert_eq(reader.next_record() is None, true)
  check_source(src, b"id,name\n1,\"a,b\"\n2,c")
}
