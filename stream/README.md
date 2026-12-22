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

## Test a positional reader (source checkout)

Use a known fixture independent of the reader. This example needs the stream package and moonvar/slice in the caller. The core has no moonvar dependency.

~~~moonbit
let src = @slice.BytesSource::of(b"abc"[:])
@stream.test_reader(
  (off, dst) => src.read_at(off.to_int64(), @slice.MutByteSlice::of(dst)),
  expected=b"abc",
)
~~~

The callback receives a byte offset and a writable `FixedArray[Byte]`. Fill its prefix and return the count. For a nonempty request before EOF, any positive count within both the buffer and remaining content is legal. Return zero for an empty buffer or at EOF. Unexpected errors propagate. The first mismatch identifies the offset, requested capacity and count or differing byte (decimal).

Adapted from [Go TestReader](https://github.com/golang/go/blob/go1.24.0/src/testing/iotest/reader.go#L101-L249). Cycle through 1, 2 and 3 byte requests, advancing by actual progress. Check EOF, whole and oversized requests, and revisit each byte in reverse order. Before each call the expected region is filled with the complement of the expected bytes so an unwritten zero cannot pass. Work is linear in fixture length, capped at 32,768 bytes. This is a positional fixture check. It does not test a seek cursor, all offset/size combinations or CSV semantics. [Run the two consumer tests](../integration/downstream/csv/reader_wbtest.mbt) for those separate CSV expectations.

## Script short reads and I/O failures (source checkout)

`PartialRead` ports the synchronous read operations from Rust [partial-io 0.5.4](https://github.com/sunshowers-code/partial-io/tree/d082d7d7859506d81752e688b3ac9f322af2c64c). It works with a caller-supplied reader and its own error type. No Rust runtime is needed. This API is newer than Mooncakes 0.5.0.

~~~moonbit
///|
priv suberror TestIO {
  Interrupted
}

///|
test "retry starts where the previous short read ended" {
  let plan : @stream.PartialRead[TestIO] = @stream.PartialRead::new([
    Limited(2), Err(Interrupted), Unlimited,
  ])
  let data = b"abcd"
  let mut offset = 0
  let read = fn() -> Bytes raise TestIO {
    plan.read(data.length() - offset, n => {
      let start = offset
      offset += n
      data[start:offset].to_owned()
    })
  }
  assert_eq(read(), b"ab")
  try {
    ignore(read())
    fail("expected an interruption")
  } catch {
    Interrupted => ()
    e => raise e
  }
  assert_eq(read(), b"cd")
  assert_eq(plan.remaining(), 0)
}
~~~

- Each call consumes one step, even if the source raises. `Limited(n)` asks for at most the smaller of the destination length and `n`. The source may return less. A negative limit is invalid. Explicit zero delegates a zero-length request and can look like EOF.
- `Err(e)` raises the given error without calling the source. `Unlimited` and calls past the end pass through. The caller controls retries. Use the length of the actual destination and respect the limit in the callback.
- Construct a fresh script for every replay. Check the result and `remaining()` so a fault scheduled after a premature stop cannot go unnoticed. When varying cuts, build one `Limited` per part before appending the error. Keeping a fault at a byte offset requires that the underlying source fill those requests.

See the [moonvar and mooncsv tests](../integration/downstream/csv/partial_read_wbtest.mbt) for a real `ByteSource` adapter, a true EOF and an injected error across all eight partitions of a four-byte prefix.

## Sweep read failures (source checkout)

This is a read-side adaptation of [SQLite's I/O error tests](https://www.sqlite.org/testing.html#i_o_error_testing). Run `@stream.sweep_reads(error, check, ops~, limit=...)` with a fresh deterministic consumer inside `check(plan, fault)`. The plan is a `PartialRead`. Reuse the same adapter as for a hand-written script. `ops` defaults to an empty script.

| Callback input | Expected behavior |
|---|---|
| `None` | Check the normal result. Count every call, including a read that returns EOF. |
| `Some(Once(n))` | Interrupt call n before reading. A retry gets the pending script step. |
| `Some(Persistent(n))` | Interrupt every call from n onward, including retries. |

Check the delivered records and the specific error. Return `false` on a mismatch to stop with the mode and one-based read number. Unexpected exceptions propagate. Use `point.at()` for the call number. To replay one case, pass the same script and `fault=(Persistent(2), error)` to `PartialRead::new`.

For N control reads the sweep returns N after 1 + 2N runs, in ascending order, once then persistent. Set a positive `limit` on N. Zero reads or exceeding the limit raises `Invalid`. Failing to reach a planned call raises `Unstable`. Bound retries in the consumer. The sweep cannot interrupt a blocked callback and does not enumerate branches reachable only after another fault.

See the [two runnable tests](../integration/downstream/csv/partial_read_wbtest.mbt) for positional retries and CSV row recovery with `cut_plans`.

## Locate one adjacent pass/fail pair (source checkout)

Given an explicit `expected : @stream.Observation` and the same fresh-reader callback as `check`, bracket two first-read lengths on the same bytes. For example, if `report.cuts` contains one split, try that offset against the whole read. Use the expectation for `report.data`, which can differ from the original input.

~~~moonbit
let edge = @stream.locate_boundary(
  report.data, observe, left=report.cuts[0], right=report.data.length(), expected~,
)
match edge {
  @stream.Adjacent(passing~, failing~, failure~) =>
    println("pass=\{passing}, fail=\{failing}, events=\{failure.events}")
  @stream.Unbracketed => println("endpoints do not bracket the contract")
  @stream.OtherOutcome(k) => println("third result at \{k}, no pair")
}
~~~

Use `1 <= left < right <= data.length() <= 32768`. Each offset means exactly one split, with the entire remainder in the second read. The final offset means `[]`. Each probe runs twice and raises `Unstable` on drift. An endpoint passes only when code, value and events all match. Bisection preserves the other endpoint’s complete observation and stops on a third outcome. At most `2 × (2 + ceil(log2(right - left)))` observer calls find one local transition or stop early. No global ordering is assumed. Matching endpoint labels tell you nothing about the interior. The [CSV adapter](../integration/downstream/delivery.mbt.in) uses a completed record between two failing endpoints.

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
