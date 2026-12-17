# Auditing all distinct proposals through the public API

From the repository root, use the SDK pinned in `toolchain.lock.json`, Python 3.12 and Node. Choose a fresh output directory.

```sh
python -B scripts/verify-distinct.py --out work/distinct-a
```

The [driver](../../scripts/verify-distinct.py) builds an isolated workspace with the local library. The [consumer](main.mbt) gives the original input and cuts one missing event. Every other valid delivery agrees with the reference. No proposal can replace the original, so a complete search must visit *every* alternative. This also exercises the case in which a failed comparison is already minimal.

The independent oracle selects subsequences within each original chunk, discards empty chunks and enumerates subsets of the remaining boundaries. Two surviving chunks from different original chunks always have at least one old separator between them. Retaining any one of the separators produces the same new boundary. The set of results removes duplicate values and the original. Without an explicit domain the oracle keeps the bytes fixed.

The test compares exact traces as sets and checks nondecreasing order by byte count, then cut count. Ties may occur in any order. It also verifies paired observations, the initial and final confirmations, and the total callback count. For one-less-than-sufficient budgets, it checks reachability and accounting without requiring a particular heuristic or a budget-hit flag.

| Scope per backend | Count |
| --- | ---: |
| Fixtures | 1,377 |
| Comparisons | 2,687 |
| Exactly sufficient budget | 1,375 |
| One below sufficient | 1,310 |
| Alternatives exceed 4,096 | 2 |
| All distinct proposals in complete runs | 41,434 |

Every sequence of bytes 00 and FF up to length five runs with every cut pattern and both byte policies. Additional cases include mixed binary data, a 126-byte repeated run split in half (4,095 alternatives), 4,096 identical bytes (4,096 alternatives), and 4,096 fixed bytes with 12 or 13 cuts (4,095 or 8,191 alternatives). The 263 zero-budget comparisons include 65 that have no legal alternative. These are finite, synthetic checks. They assume deterministic pure observers and an unrestricted domain whenever byte edits are enabled.

The full driver writes `consumer/examples.mbt` **inside its output directory**. For a three-row manual check, keep the supplied [examples](examples.mbt) and use this package in a local SDK workspace alongside MoonProbe. Each JSON line records certification, budget hit, attempt count and paired observations represented once. A numeric payload means that many bytes from the start of the original, after checking the bytes match. Other payloads use base64. In the first example the unique alternatives to `A|A` are the empty input, `A` and uncut `AA`.

The output directory contains the generated fixtures, raw JS and Wasm-GC traces, compiler diagnostics and `summary.json`. Local logs can contain absolute paths. The digest in the summary covers the complete JSON Lines trace with LF endings.

All three targets also emit the preflight estimate as the fifth field, using -1 when the public API returns None. It must match the independent proposal count up to 4,096, including when the supplied budget is too small. JS, Wasm and Wasm-GC must agree byte for byte.
