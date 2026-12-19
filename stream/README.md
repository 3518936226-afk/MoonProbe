# Test a streaming parser

Run `moon add 3518936226-afk/moonprobe@0.5.0`. Add a test-only import to your `moon.pkg`.

```moonbit
import {
  "3518936226-afk/moonprobe/stream",
} for "test"
```

Save this as `partition_test.mbt` and run `moon test --target wasm-gc`.

```moonbit
///|
test "LF positions are absolute across feeds" {
  @stream.assert_chunks(
    b"a\r\nbc\nd",
    parts => {
      let events = []
      let mut offset = 0
      for part in parts {
        for byte in part {
          if byte == b'\n' {
            events.push(offset.to_string())
          }
          offset += 1
        }
      }
      { code: "EOF", value: offset.to_string(), events, }
    },
    expected={ code: "EOF", value: "7", events: ["2", "5"], },
    exhaustive=true,
  )
}
```

Create a new parser on each callback. Feed its borrowed byte views in order and finish once. Include records delivered before a parse error in `events`. Map an expected parser rejection to a stable `code`. Let unexpected harness exceptions propagate.

- Keep the default `@stream.Strict` for repeatability checks. Set `mode=@stream.Quick` for deterministic parsers. It samples passing plans once and rechecks both sides before reporting a mismatch. A passing plan can hide intermittent behavior.
- `expected` checks the original unsplit observation. An `ORACLE` failure can expose a result that is wrong for every schedule.
- `FAIL` means a repeated observation changed with the split. `UNSTABLE` means a second observation under the same conditions differed.
- `exhaustive=true` accepts 2–14 bytes. A successful seven-byte example checks 63 nonempty cut sets. Ordinary bounded search and replay accept up to 32 KiB. Prefix and reference checks remain capped at 4 KiB.
- For a report, use `@stream.start_check(data).run_chunks(observe)`. Saving its JSON also saves the input and observed values. Share only public fixtures.
- The default assertion reduces cuts while retaining the original bytes. Set an admissible input domain when reducing data. A reduced witness need not be globally minimal.

## Use the same plans for two readers (source checkout)

`check` stops at a failure. When measuring multiple implementations, iterate scheduled cuts directly so that an early difference cannot change the budget.

~~~moonbit
let plans = @stream.cut_plans(data.length(), limit=31, pairwise=true)
for cuts in plans {
  compare_readers(data, cuts)
}
~~~

Here `compare_readers` is your callback. Run the unsplit input separately. The iterator yields at most `limit` distinct nonempty schedules, each in its own array. It uses the same 2–32,768 byte bounds, seed and order as `check`. It performs no reads or shrinking. See the [equal-budget CSV example](../integration/downstream/delivery.mbt.in). This API postdates the published 0.5.0 library.

[Pull reader and JSON Lines examples](https://github.com/3518936226-afk/MoonProbe/tree/main/integration/downstream) · [Replay and reference models](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/REFERENCE.md) · [Async](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/ASYNC.md)
