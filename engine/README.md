# Check JSON contracts in MoonBit

Run `moon add 3518936226-afk/moonprobe@0.4.1` and add this test-only import to `moon.pkg`.

```moonbit
import {
  "3518936226-afk/moonprobe/engine",
} for "test"
```

Save as `contract_test.mbt` in the same package and run `moon test --target wasm-gc`. Compile the schema once when checking multiple values.

```moonbit
///|
test "validate a non-empty message" {
  let schema = @engine.compile_schema({ "type": "string", "minLength": 1 })
  assert_true(@engine.validate_ir(schema, "雪") is None)
  guard @engine.validate_ir(schema, "") is Some(violation) else {
    fail("unexpected acceptance of an empty message")
  }
  assert_eq(violation.code, "MIN_LENGTH")
}
```

`compile_schema` accepts a bounded JSON Schema subset. Unsupported constructs can raise `ProbeError`. Handle a rejected schema separately from a rejected instance. Use `parse_bounded_json` for input text so duplicate keys and excessive nesting are detected.

[Supported keywords and limits](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/support-matrix.md) · [Generate and run 16 cases](https://github.com/3518936226-afk/MoonProbe/tree/main/examples/library) · [Compatibility notes](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/engine-fixes.md)
