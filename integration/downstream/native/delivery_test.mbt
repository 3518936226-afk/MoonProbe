///|
/// The later syntax error must follow the first complete record.
/// Copy this file to mooncsv/src/. Only the parser's existing imports are used.
fn check_delivery(
  data : Bytes,
  size : Int,
  header : Bool,
  expected : String,
) -> Unit raise {
  let reader = @mooncsv.SourceReader::from_source(
    @slice.BytesSource::of(data[:]),
    dialect={ ..@mooncsv.Dialect::csv(), has_header: header },
    chunk_size=size,
  )
  let delivered = []
  try {
    if header && reader.headers() is Some(h) {
      delivered.push(h.fields().to_owned())
    }
    while reader.next_record() is Some(row) {
      delivered.push(row.fields().to_owned())
    }
    fail("expected a syntax error in the second record")
  } catch {
    @mooncsv.BareQuote(line=2, col=2) => ()
    e => raise e
  }
  if delivered.is_empty() {
    fail("missing \{expected} before BareQuote(2,2)")
  }
  assert_eq(delivered, [[expected]])
}

///|
test "normal records reach EOF" {
  let reader = @mooncsv.SourceReader::from_source(
    @slice.BytesSource::of(b"a\nb\n"[:]),
    dialect={ ..@mooncsv.Dialect::csv(), has_header: false },
    chunk_size=4,
  )
  assert_eq(reader.next_record().unwrap().fields(), ["a"][:])
  assert_eq(reader.next_record().unwrap().fields(), ["b"][:])
  assert_true(reader.next_record() is None)
}

///|
test "short read at offset three" {
  check_delivery(b"a\nb\"", 3, false, "a")
}

///|
test "whole read keeps the first row" {
  check_delivery(b"a\nb\"", 4, false, "a")
}

///|
test "whole read keeps the header" {
  check_delivery(b"h\nx\"", 4, true, "h")
}
