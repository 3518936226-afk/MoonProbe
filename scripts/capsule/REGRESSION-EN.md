# Replay a regression set in CI

The extracted Node trial includes both the single-record and batch commands. Run it from any directory with one trusted local adapter and one or more saved failures. Use `--split FILE` for format 1 and `--reference FILE` for format 2. Repeat either flag in the order you want.

## Try both formats

From the trial directory, generate two real decoder witnesses using the affected Node.js 24.20.0 runtime. The next two commands each return 1 when the issue reproduces. Use fresh filenames. A runtime that has fixed the issue may produce a passing report, which cannot serve as a failure witness.

```sh
node stream-cli.mjs check reader.mjs amount.bin --out split.json
node stream-cli.mjs compare reader.mjs embedded.bin --cuts 2 --out model.json
```

Replay both with the original reader, then with the corrected asynchronous reader.

```sh
node regression.mjs reader.mjs --split split.json --reference model.json
node regression.mjs web-fixed.mjs --async --timeout-ms 30000 --split split.json --reference model.json
```

Expect `FAIL` and exit 1 on the affected reader, then `PASS` and exit 0 on the corrected reader. In CI, run the replay command against your own adapter and saved failures.

## Read the result

The script writes one JSON line. It runs each file in a new CLI process, keeps duplicates, and continues after individual errors. The first matching row determines the overall result.

| Status | Exit | Meaning |
| --- | ---: | --- |
| ERROR | 2 | A file, adapter, CLI response or timeout prevented replay |
| CHANGED | 3 | A different failure appeared or observations were unstable |
| FAIL | 1 | The recorded difference still occurs on at least one input |
| PASS | 0 | All original and reduced inputs now agree with their controls |

`counts` groups statuses. Each entry in `results` identifies the argument by its one-based index, mode and basename. `originalDiff` and `reducedDiff` indicate which inputs still disagree. Errors have a short `reason`. Invalid command syntax returns ERROR before starting the batch.

Each synchronous process has a 30-second limit. With `--async`, the CLI enforces a per-file worker timeout of 30 seconds by default. Set `--timeout-ms` to 1–600000 only with `--async`. The outer process allows five more seconds for startup and cleanup. Each child has a 4 MiB stdout limit. Keep adapter logs off stdout.

The script never loads an adapter from a witness. It suppresses raw reports and child messages, but filenames are visible. Adapters still run as trusted local code with full I/O access. Saved witnesses may contain sensitive inputs.

To check the trial itself on Node 24.20.0, run `node regression-test.mjs --out replay-test` with a new output directory.
