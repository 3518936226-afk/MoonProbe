///|
/// Copy this file alone to mooncsv/src/. Limit only the first read.
/// A fixed chunk_size would split the remaining bytes again.
priv struct BoundaryInput {
  data : Bytes
  first : Int
}

///|
impl @slice.ByteSource for BoundaryInput with fn length(self) {
  self.data.length().to_int64()
}

///|
impl @slice.ByteSource for BoundaryInput with fn read_at(self, off, dst) {
  let start = off.to_int()
  let end = if start < self.first { self.first } else { self.data.length() }
  if start >= end || dst.is_empty() {
    return 0
  }
  let stop = end.min(start + dst.length())
  dst.copy_from(self.data[start:stop])
  stop - start
}

///|
fn check_boundary_read(first : Int) -> Unit raise {
  let data = b"00AK,small_airport,Lowell Field,450,NA,US,US-AK,Anchor Point,,,00AK,00AK,\x2259.947733, -151.692524\x22\x0a00AL,small_airport,Epps Airpark,820,NA,US,US-AL,Harvest,,,00AL,00AL,\x2234.86479949951172, -86.77030181884766\x22\x0a"
  let expected = [
    b"00AK",
    b"small_airport",
    b"Lowell Field",
    b"450",
    b"NA",
    b"US",
    b"US-AK",
    b"Anchor Point",
    b"",
    b"",
    b"00AK",
    b"00AK",
    b"59.947733, -151.692524",
  ]
  let source : BoundaryInput = { data, first }
  let reader = @mooncsv.SourceReader::from_source(
    source,
    dialect={ ..@mooncsv.Dialect::csv(), has_header: false, max_field_bytes: 32 },
    chunk_size=data.length(),
  )
  let rows = []
  try {
    while reader.next_byte_record() is Some(row) {
      rows.push((row.line(), row.to_array()))
    }
    fail("expected a field limit error in the second record")
  } catch {
    @mooncsv.Exceeded(kind="field_bytes", limit=32, got=33) => ()
    e => raise e
  }
  if rows.is_empty() {
    fail("missing row 1 after first read of \{first} bytes before field_bytes(32,33)")
  }
  assert_eq(rows, [(1, expected)])
}

///|
test "deliver row 1 with first read 97" {
  check_boundary_read(97)
}

///|
test "deliver row 1 with first read 98" {
  check_boundary_read(98)
}

///|
test "deliver row 1 with first read 199" {
  check_boundary_read(199)
}

///|
test "deliver row 1 with first read 200" {
  check_boundary_read(200)
}
