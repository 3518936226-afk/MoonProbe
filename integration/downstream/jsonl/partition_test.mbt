///|
test "record bytes, offsets and recovery survive simultaneous splits" {
  // A four-byte JSON string at the limit, a long line, then an EOF record.
  let input = b"\"\xc3\xa9\"\r\n12345\n0"
  @stream.assert_chunks(
    input,
    parts => {
      let scanner = @jsonl.Scanner::new(max_line_bytes=4)
      let results = []
      for part in parts {
        for record in scanner.feed_records(part) {
          results.push(record)
        }
      }
      if scanner.finish_record() is Some(last) {
        results.push(last)
      }
      let events = results.map(record => {
        match record {
          Accepted(r) => "\{r.line}@\{r.byte_offset}:\{@utf8.decode(r.bytes)}"
          Rejected(f, ..) => "\{f.line}@\{f.byte_offset}:\{f.kind.code()}"
        }
      })
      let counts = scanner.counts()
      { code: "EOF", value: "\{counts.valid}/\{counts.invalid}", events, }
    },
    expected={
      code: "EOF",
      value: "2/1",
      events: ["1@0:\"é\"", "2@6:line_too_long", "3@12:0"],
    },
    exhaustive=true,
  )
}
