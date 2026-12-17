///|
/// Bytes 22 61 5c stop inside an escape. No string leaf is complete.
/// Compare the last visible prefix, not the count of delta events.
test "same decoded prefix before an unfinished escape" {
  for chunks in [[b"\"a", b"\\"], [b"\"a\\"]] {
    let p = @moonstream.Parser::new()
    let view = @preview.Preview::new()
    let mut text = ""
    let mut end = 0
    let mut complete = false
    let all = []
    for chunk in chunks {
      all.append(p.feed(chunk))
    }
    let (tail, status) = p.finish()
    all.append(tail)
    view.apply_all(all)
    for ev in all {
      match ev {
        StringDelta(text=part, span~, ..) => {
          text += part
          end = span.end
        }
        ValueComplete(..) => complete = true
        _ => ()
      }
    }
    assert_true(status is Incomplete(pos=3, ..))
    assert_false(complete)
    inspect(text, content="a")
    inspect(end, content="2")
    assert_true(
      view.lookup(@moonstream.Path::root()) is IncompleteString(text="a"),
    )
  }
}
