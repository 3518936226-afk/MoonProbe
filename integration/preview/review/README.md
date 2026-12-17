# A three-byte question about incomplete string previews

On [MoonStream 16926f1](https://github.com/trail-it/moonstream/tree/16926f17d9ca20920cde2ffbb94e3f97da7c00de), these bytes end just after the first backslash in a JSON string. The decoded scalar `a` is already complete. The escape is still pending.

| Calls to `feed`, in hexadecimal | Normalized text | Root preview | Finish |
|---|---|---|---|
| `22 61 5c` | empty | Missing | Incomplete at 3 |
| `22 61` then `5c` | a | IncompleteString(a) | Incomplete at 3 |

[Section 6](https://github.com/trail-it/moonstream/blob/16926f17d9ca20920cde2ffbb94e3f97da7c00de/core/docs/semantics.md#L62-L74) defines equivalence after merging adjacent deltas. Does that guarantee extend to an unfinished prefix delivered to a preview consumer? The proposed test assumes it does. Either interpretation could be documented explicitly. This reproducer does not establish a final-document error. No complete leaf is emitted in either run.

## Reproduce in isolation

Use a disposable LF checkout of the commit above. To avoid automatic CRLF conversion, run `git -c core.autocrlf=false archive --format=zip -o core.zip 16926f17d9ca20920cde2ffbb94e3f97da7c00de core` in a MoonStream checkout and unzip it into an empty directory with no parent MoonBit workspace. Keep this review directory next to that copy. Run from the empty directory using MoonBit 0.1.20261126. Neither MoonProbe nor third-party MoonBit dependencies are needed. All commands below use relative paths.

1. Inside `core`, run `moon test --target wasm-gc --frozen`. Expect all 116 upstream tests to pass.
2. Copy `MoonStream-Review/previews_test.mbt` into `core/`. Run the same command there. The new assertion expects `a` and observes an empty string. The 116 earlier tests still pass.
3. To evaluate the proposal, return to the directory containing `core/`. Inspect `MoonStream-Review/decoded-prefix.patch`. Run `git -c core.autocrlf=false apply --no-index --check MoonStream-Review/decoded-prefix.patch` then `git -c core.autocrlf=false apply --no-index MoonStream-Review/decoded-prefix.patch`.
4. Inside `core` run the same test command. Expect 117 passes. Repeat with `--target js` (requires Node) or `--target wasm`. Keep upstream's existing warning settings. No snapshot update is necessary.

## What the optional patch does

The original flush waits for the plain string state. An incomplete escape can suppress characters already decoded in the current call. The two local edits remember the exclusive byte end of the last completed scalar and use that end whenever flushing value text. A pending escape contributes no bytes to that span. Object keys remain excluded. This policy may change how soon an incomplete string becomes visible. It does not authorize executing partial JSON.

The patch is a local proposal. Please review the desired prefix policy separately from its implementation. A useful follow-up is to compare original and changed event timing on an application trace, including discarded partial responses. `checks.json` records local results and SHA-256 digests for LF files. The source and patch context come from trail-it/MoonStream under Apache-2.0. Modified files are `core/parser.mbt` and `core/scanner.mbt`. The added test and notes are provided under the same license. See `LICENSE`.

