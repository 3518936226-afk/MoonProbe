///|
/// Two consecutive, unedited records from OurAirports. The second record
/// takes the coordinates field past 32 bytes. Copy into mooncsv/src/.
fn before_limit(data : Bytes, size : Int) -> Array[Array[String]] raise {
  let reader = @mooncsv.SourceReader::from_source(
    @slice.BytesSource::of(data[:]),
    dialect={ ..@mooncsv.Dialect::csv(), has_header: false, max_field_bytes: 32 },
    chunk_size=size,
  )
  let rows = []
  try {
    while reader.next_record() is Some(row) {
      rows.push(row.fields().to_owned())
    }
    fail("expected the field byte limit")
  } catch {
    @mooncsv.Exceeded(kind="field_bytes", limit=32, got=33) => ()
    e => raise e
  }
  rows
}

///|
test "read size preserves the prefix before a field limit" {
  let data = b"00AK,small_airport,Lowell Field,450,NA,US,US-AK,Anchor Point,,,00AK,00AK,\"59.947733, -151.692524\"\n00AL,small_airport,Epps Airpark,820,NA,US,US-AL,Harvest,,,00AL,00AL,\"34.86479949951172, -86.77030181884766\"\n"
  // At 199 the quoted field has exactly 32 bytes. At 200 it exceeds the cap.
  let short = before_limit(data, 199)
  assert_eq(short, [
    [
      "00AK", "small_airport", "Lowell Field", "450", "NA", "US", "US-AK",
      "Anchor Point", "", "", "00AK", "00AK", "59.947733, -151.692524",
    ],
  ])
  let next = before_limit(data, 200)
  let whole = before_limit(data, data.length())
  if next.is_empty() && whole.is_empty() {
    fail("read 199 kept 00AK but 200 and 206 dropped it before field_bytes(32,33)")
  }
  assert_eq(next, short)
  assert_eq(whole, short)
}
