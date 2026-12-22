# Test a streaming parser with MoonProbe

A short read, a partial UTF-8 scalar or a split CRLF can change which records a caller sees, even when the final result looks right. MoonProbe checks the same byte stream under different schedules. Tests can also declare an independent expected observation. This matters when every schedule loses the same event.

## First test

In a MoonBit module, run `moon add 3518936226-afk/moonprobe@0.6.0`. This records a module dependency. Import the stream package in the test section of the relevant `moon.pkg`.

~~~moonbit
import {
  "3518936226-afk/moonprobe/stream",
} for "test"
~~~

Save the following as `partition_test.mbt` in that package. Run `moon test --target wasm-gc`. To see a failure, keep the declaration in place and insert `offset = 0` immediately after `for part in parts {`. Run it again. Expect `MoonProbe FAIL EVENT` and `reducedCuts=[2]`. Remove that extra line to restore the passing test.

~~~moonbit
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
~~~

The seven-byte example has six interior boundaries and 63 nonempty cut sets. A test passes only when the original, unsplit observation matches the oracle and the checked partitions agree. MoonProbe repeats observations to detect instability. The callback count is higher than the schedule count.

## Replace the callback

1. Create an empty decoder for each callback. Feed each immutable `BytesView` in order and finish once. A cut can be inside a scalar.
2. Normalize only what the decoder promises. For an event stream, include complete records and their offsets in `events`. Preserve events emitted before errors. Ignore arbitrary callback counts and clock readings.
3. Map expected parser rejections to stable statuses in `code`. Let harness errors propagate. An exception stops the test. Keep input and observer secrets out of thrown error text.
4. Use `expected` for one fixture or a [reference model](../REFERENCE-EN.md) for a family of inputs. A successful partition-only check says nothing about an error common to every schedule.

For exhaustive coverage use 2–14 bytes. An explicit budget too small for exhaustive mode raises before any observations. Larger MoonBit samples up to 32 KiB default to 256 candidate schedules. Prefix and reference searches retain the 4 KiB limit. The default `@stream.Strict` repeats every observation. `mode=@stream.Quick` checks successes once and confirms suspected failures, so use it only for deterministic decoders. Pairwise mode covers interactions between positions within its documented budget. See [the protocol](STREAM.md) for bounds.

## Save a reproducer

Use `@stream.start_check(data).run_chunks(observe)` for a report. If the status is `FAIL`, inspect `report.cuts` and `report.data`. The default reducer changes cut points only. To allow byte removal, supply an admissible domain or set `json_mode=true`. Reduction is bounded. It does not prove a global minimum.

For a trusted local corpus save `report.to_json().stringify()`. Use `@stream.start_verify(saved).run_chunks(observe)` with the same domain to replay the original and reduced cases. A passing replay validates both schedules. The saved record contains input bytes and observation values. Assertion diagnostics omit them.

## Try actual downstream code

Run `python -B scripts/verify-downstream.py --out work/first-run --target js` from the MoonProbe checkout with Git, Python 3.11+ and MoonBit RC2. The [CSV adapter](../integration/downstream/csv/main.mbt) compares short reads before a syntax error. The [JSON Lines test](../integration/downstream/jsonl/partition_test.mbt) checks 4,095 multi- and single-cut schedules.

For a ready-to-run regression, open the [offline CSV lab](../integration/csv-lab/README.md), choose a byte boundary and export the test module. The ZIP includes the bytes. Use public examples when reporting a problem.

The [downstream guide](../integration/downstream/README.md) explains isolated modules, negative controls and offline replays. Reports from this repository distinguish local runs, upstream proposals and independent adoption. To share a case, start with [a small public fixture](../CONTRIBUTING.md).
