# Reproduce two reducer cost comparisons

Both experiments run from the source snapshot. They use the pinned SDK, Python 3.12 and Node 24.20.0. No older checkout or network access is needed. Start at the repository root with unused output paths.

~~~sh
python -B scripts/replay-benchmark.py round5 --out work/compare-old
python -B scripts/replay-benchmark.py round5 --reverse --out work/compare-old-reverse
python -B scripts/replay-benchmark.py prefix --out work/compare-direct
python -B scripts/replay-benchmark.py prefix --reverse --out work/compare-direct-reverse
~~~

Add `--prepare-only` to reconstruct and verify the inputs and the measurement program without starting a benchmark. The [runner](../../scripts/replay-benchmark.py) checks the hashes of the exact 31 files for each side. It applies the recorded line edits to new in-memory copies only. The deployment SDK, reference libraries, and your working tree stay unchanged.

**round5** compares the fifth and sixth round using the same earlier JS adapter so that the additional public export cannot change the interface being timed. Three production source files differ. Two implement the reducer. The third factors the serialization limit into a shared helper for both failure formats. Inputs are small enough that none requires the full oversized-record check. The program applies each witness to both original and corrected observers on both implementations.

**prefix** starts with the current code and removes only the direct prefix branch from `stream/exact.mbt`. The two implementations use today's same JS bridge. The [fixture](changes.json) also reconstructs the instrumentation from the shared benchmark program. It hashes the complete reference, observation and domain callback sequence outside the timed loop. If any outcome or callback changes, the comparison stops.

Each fresh output has a `run/` directory with the raw batch durations, build inputs, case outcomes and a human-readable table. The driver verifies source hashes and call counts against the stored experiment. It does not impose a speed threshold. Timing varies with the host and concurrent work. Read the [trade-offs](../../docs/BENCHMARK.md) before setting a budget.
