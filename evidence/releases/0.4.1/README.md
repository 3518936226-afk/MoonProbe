# 0.4.1 reproducibility record

Run `python -B scripts/check-evidence.py` at the repository root to check internal consistency. Regenerate results with the [downstream](../../../integration/downstream/README.md) and [CSV lab](../../../integration/csv-lab/README.md) instructions. These are tests performed by MoonProbe.

| Question | Record | Scope |
| --- | --- | --- |
| What shipped in 0.4.0? | [Registry install](registry-0.4.0.json) | Empty module cache, matching archive and three tutorial runs. The install succeeded even though the portal README was missing. |
| Does the 0.4.1 package include six landing pages? | [File hashes](archive-files.json) and [doc generation](guide.json) | A local package check builds the documentation, checks the actual README data and runs examples including a deliberate offset fault. After publication run `python -B scripts/verify-portal.py --live 0.4.1` separately. |
| Does the adapter detect the original problem? | [Downstream](downstream.json) | Short-circuiting search, fixed read sizes, single-cut control and an artificial JSON Lines regression. |
| Can the two proposed changes be checked at their submitted commits? | [PR verification](proposals.json) | CSV baseline, failure, fix. JSON Lines tests use the public 0.4.0 package and preserve all 24 packaged files. |
| How many plans disagree with the manual expectations? | [Every plan](census.json) and [separate driver](independent.json) | 13,520 nonempty cut sets and ten whole reads **per reader**. Three backends repeat the same data. |
| Do downloaded modules work? | [Generated modules](regressions.json) and [offline browser run](lab-browser.json) | Two browser ZIPs match the tested files. 11 modules × 2 readers × 3 backends, with six expected differences per backend on the original. |

The original delivered fewer records or headers than expected on 2,076 plans, including six whole reads. A single 14-byte example contributes 2,048 of these. The candidate had zero on this corpus. The 6,330 plans differing from the original whole read include cases that **restore** a missing row. These are overlapping measurements, not rates for real traffic or counts of distinct defects.

[Current files](sources.json) pin normalized source text. [Previous inputs](previous-inputs.json) preserve the exact text of changed files from the 0.4.0 tree for historical checks. Registry ZIPs can vary in container metadata. Compare the individual uncompressed file hashes as well as the ZIP digest.

[CSV proposal](https://github.com/moonbitstack/mooncsv/pull/1) · [JSON Lines proposal](https://github.com/bingchen10086/jsonl-inspector/pull/1) · [MoonStream question](https://github.com/trail-it/moonstream/issues/1). Follow those links for maintainer decisions. No external endorsement is implied.
