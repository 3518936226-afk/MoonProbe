///|
test "wide arrays reduce under the default budget even with both endpoints required" {
  let zeros = Array::make(512, "0").join(",")
  for
    (body, expected) in [
      ("\"X\"," + zeros, b"[\"X\"]"),
      (zeros + ",\"X\"", b"[\"X\"]"),
      ("\"X\"," + zeros + ",\"Y\"", b"[\"X\",\"Y\"]"),
    ] {
    let data = @utf8.encode("[" + body + "]")
    let target = fn(b : Bytes, cuts : Array[Int32]) -> @stream.Observation {
      let bad = !cuts.is_empty() &&
        b.find(b"\"X\"") is Some(_) &&
        (expected.length() == 5 || b.find(b"\"Y\"") is Some(_))
      { code: if bad { "LOST" } else { "OK" }, value: "", events: [], }
    }
    let report = @stream.check(data, target, json_mode=true, domain=b => {
      b.has_prefix(b"[")
    })
    @debug.assert_eq(report.budget_hit, false)
    @debug.assert_eq(report.data, expected)
    @debug.assert_eq(
      @stream.verify_witness(report.to_json().stringify(), target).status,
      "FAIL",
    )
  }
}

///|
test "nested object spans retain raw escape spellings and both boundary fields" {
  let props = Array::makei(192, i => "\"k" + i.to_string() + "\":[0,1]").join(
    ",",
  )
  let left = "{\"a\":\"\\u1234\""
  let right = "\"b\":\"\\u5678\"}"
  let data = @utf8.encode(left + "," + props + "," + right)
  let target = fn(b : Bytes, cuts : Array[Int32]) -> @stream.Observation {
    let bad = !cuts.is_empty() &&
      b.find(b"\\u1234") is Some(_) &&
      b.find(b"\\u5678") is Some(_)
    { code: if bad { "LOST" } else { "OK" }, value: "", events: [], }
  }
  let report = @stream.check(data, target, json_mode=true, domain=b => {
    b.find(b"\"a\"") is Some(_) && b.find(b"\"b\"") is Some(_)
  })
  @debug.assert_eq(report.data.length(), (left + "," + right).length())
  @debug.assert_eq(report.data, @utf8.encode(left + "," + right))
  @debug.assert_eq(
    @stream.verify_witness(report.to_json().stringify(), target).status,
    "FAIL",
  )
}
