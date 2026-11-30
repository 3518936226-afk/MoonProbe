///|
test "J01 bounded parser preserves depth, strings and duplicate rejection" {
  let within = String::make(32, '[') + "0" + String::make(32, ']')
  let _ = parse_bounded_json(within)
  let beyond = "[" + within + "]"
  let rejected = try {
    let _ = parse_bounded_json(beyond)
    false
  } catch {
    Invalid(_) => true
  }
  @debug.assert_eq(rejected, true)
  @debug.assert_eq(
    parse_bounded_json("\"[[[\\\"{{{\""),
    Json::string("[[[\"{{{"),
  )
  @debug.assert_eq(parse_bounded_json("\"\\\\\""), Json::string("\\"))
  let duplicate = try {
    let _ = parse_bounded_json("{\"x\":1,\"x\":2}")
    false
  } catch {
    Invalid(_) => true
  }
  @debug.assert_eq(duplicate, true)
}
