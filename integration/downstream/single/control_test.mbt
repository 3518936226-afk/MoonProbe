///|
test "control and every single split preserve the expected record sequence" {
  let input = b"\"\xc3\xa9\"\r\n12345\n0"
  for split in 0..<input.length() {
    let scanner = @jsonl.Scanner::new(max_line_bytes=4)
    let rows = []
    if split > 0 {
      rows.append(scanner.feed_records(input[:split]))
    }
    rows.append(scanner.feed_records(input[split:]))
    if scanner.finish_record() is Some(last) {
      rows.push(last)
    }
    guard rows is [Accepted(a), Rejected(b, ..), Accepted(c)] else {
      fail("lost a row at split \{split}")
    }
    assert_true(
      a.bytes == b"\"\xc3\xa9\"" && a.line == 1L && a.byte_offset == 0L,
    )
    assert_true(b.kind is LineTooLong && b.line == 2L && b.byte_offset == 6L)
    assert_true(c.bytes == b"0" && c.line == 3L && c.byte_offset == 12L)
    assert_true(scanner.counts().valid == 2L && scanner.counts().invalid == 1L)
  }
}
