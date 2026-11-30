///|
fn main {
  let report = try {
    let spec = @probe.load_spec({
      "name": "echo_library_example",
      "adapter_id": "echo",
      "input_schema": {
        "type": "object",
        "properties": {
          "message": { "type": "string", "minLength": 1, "maxLength": 12 },
        },
        "required": ["message"],
        "additionalProperties": false,
      },
      "output_schema": {
        "type": "object",
        "properties": { "message": { "type": "string" } },
        "required": ["message"],
        "additionalProperties": false,
      },
    })
    @probe.test_report(spec, 20261123, 16, "fixed")
  } catch {
    @probe.Invalid(message) => {
      eprintln(message)
      panic()
    }
  }
  println(
    @probe.canonical({
      "passed": @probe.field(report, "passed"),
      "failed": @probe.field(report, "failed"),
    }),
  )
}
