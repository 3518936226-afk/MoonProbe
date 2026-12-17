# A log reader that passes every split and loses a record

This example uses a synthetic regression. The reader counts a line only when it sees LF. Given `"ok\nend"`, it reports one record even when it receives all six bytes at once. Our log format counts both nonempty lines.

## Run the example

Use the unpacked MoonProbe 0.4.0 library or [add a test to an existing module](docs/QUICKSTART.md). The registry release numbered `0.3.1` lacks the `stream` package. From the library root, run the [example](examples/reference/main.mbt) with the MoonBit SDK.

```sh
moon run examples/reference --target wasm-gc --frozen --deny-warn
```

The example exits successfully when it detects and replays the expected failure.

```text
Partitions PASS (31 splits)
Reference FAIL (expected 2, got 1)
Reduced to "o\ne" with 0 cuts
Replay FAIL before, PASS after
```

- `@stream.check` compares all 31 nonempty cut plans with the unsplit input. Every plan gives the same wrong answer.
- `spec.compare` checks one plan, here a cut after byte 3, against an independent count of nonempty lines. The `allowed` function limits inputs to nonempty strings of lowercase ASCII letters and LF. Supplying this domain also lets MoonProbe try deleting bytes.
- The shortest input that still produces **expected 2, got 1** has two letters separated by LF. Zero cuts means the bug survives a single delivery.
- `spec.verify` replays both the original and reduced examples from the same format 2 JSON record. Both fail with the old reader. Both pass once the reader counts pending text at end of input.

## Try it in a separate module

Place the unpacked library in `probe/` and create `consumer/` beside it. Copy `main.mbt` and `moon.pkg` from `probe/examples/reference/` into `consumer/`.

Create `moon.work` in the parent directory.

```moonbit
members = ["./probe", "./consumer"]
```

Create `consumer/moon.mod`. The workspace resolves the dependency locally.

```moonbit
name = "example/review"
version = "0.1.0"
import { "3518936226-afk/moonprobe@0.4.0", }
```

From the directory containing `moon.work`, run the consumer.

```sh
moon run consumer --target wasm-gc --frozen --deny-warn
```

The `wasm-gc` and `wasm` targets need only the MoonBit SDK. Running the optional `js` target also requires Node.js on your path.

For your own reader, start with fresh state on every call. Keep the model independent and change its name when the contract changes. The saved record contains the original input, so check it before sharing.
