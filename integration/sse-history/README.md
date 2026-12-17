# Replaying two SSE regressions

A split test asks whether two deliveries agree. It can miss a decoder that drops the same event every time. These examples exercise two historical revisions of the typed SSE endpoint from each side of a fix. The code came from `design/prototype/mttp` in the [gaato/mttp repository](https://github.com/gaato/mttp). Both fixes predate the released `gaato/mttp_core` package. These results concern the prototype only.

## Run from the MoonProbe root

Use the project's locked MoonBit SDK, Node 24.20.0, Git and Python 3.10 or later. Choose a new output directory each time.

```sh
python -B scripts/sse-history.py --out work/sse-first
python -B scripts/sse-history.py --offline --out work/sse-repeat
```

The first run fetches only missing commits into the bare cache shared with `verify-sse.py` at `work/stream-cache/mttp.git`. An existing checkout of the current release may lack the prototype commits. To seed the cache offline from a local Git repository containing all four revisions, run the following command.

```sh
python -B scripts/sse-history.py --offline --source /path/to/mttp --out work/sse-local
```

The script checks each pinned root and module tree, then runs the same consumer under JS and Wasm-GC. A memory-backed response supplies the exact byte chunks. The client must read every chunk, reach EOF and close the body. No HTTP request is sent. Both fixed builds receive the serialized witness produced by the corresponding older JS build.

## What the cases show

| Case | Before the fix | After the fix |
| --- | --- | --- |
| UTF-8 | [a257902](https://github.com/gaato/mttp/commit/a2579029ce05b02c03177cd87a4d62b5edba9d51) delivered `é` in one piece but emitted two replacement characters when the stream split after byte 8. Both checks failed. | [5487565](https://github.com/gaato/mttp/commit/5487565f4aa2b225edc6639f6484615bd3f44f49) passed all 2,047 nonempty cut plans and replay of the old witness. |
| Field parsing | [3ca551e](https://github.com/gaato/mttp/commit/3ca551eed17aa7fc60b2605d993bda293bcbfa40) dropped the event for all 511 nonempty cut plans and the whole input. The partition check passed. The independent expectation caught a missing event. | [60c78df](https://github.com/gaato/mttp/commit/60c78df8f28d8201e2b8c634977fe4c3e69b9400) delivered the integer on all plans and passed replay on both the original and reduced examples. |

The first input is `data: "é"\n\n`. Cut 8 falls between the bytes of the accented character. The reference fixes the payload and permits removing cuts only. The second input is `:\ndata:1\n\n` with cuts `[2,8]`. It shrinks to `data:1\n\n` with no cuts. Its domain admits one integer field with value 1, optional comment lines, LF endings and a final blank line. The minimum applies to deletions within that limited domain. Neither case claims full browser EventSource conformance.

## Evidence and source handling

The command prints one JSON summary and fails on a mismatched record. The output includes the two format 2 witnesses, per-target reports and `diagnostics.txt`, which points to local compiler logs and input hashes. The prototype snapshots predate the repository's root license file. Keep those sources, build products and compiler diagnostics local. Only original harness code and results belong in a distribution.

The locked compiler no longer accepts two scalar `to_json` calls used by the prototype. A separate schema file supplies the missing string and integer methods in the local build. The exported endpoint, parser and client files remain byte-for-byte unchanged. The historical code can emit deprecation warnings.

