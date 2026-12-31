# Contributing

Pull requests and pushes to main run the four-backend core and downstream checks. Changes to the Windows toolchain lock or its workflow also run the Windows harness on pull requests. Use **Run workflow** on both workflows for the full release review. Ordinary contributions do not need to rewrite a previous release's hashes. Before publishing, review the archive contents and bytes for the new version in `evidence/releases/<version>/archive-files.json` and run `scripts/verify-consumer.py`. Historical evidence belongs to its tagged source tree.

For a portable library change, start with `moon test engine stream --target js --deny-warn`. For changes to stream observations run `python -B scripts/verify-downstream.py --out work/check-partitions` from a clean checkout. See the [downstream tests](integration/downstream/README.md) for the RC3 setup. A small synthetic fixture, its expected records and a failing schedule are especially helpful. Feedback does not have to include a new dependency.

For the Windows process harness use a fresh D-drive checkout, PowerShell 7, MinGW GCC and the versions in toolchain.lock.json. Follow README.md for setup. Configure MOONPROBE_GCC_BIN when GCC is outside the default local installation.

Report reproducible issues using the supplied template. Include the source commit, ToolSpec (remove private data), exact command, expected/actual behavior, exit code and smallest relevant report. Do not upload credentials, access tokens or customer data. State whether the tool is a built-in fixture, this repository's real stdlib integration, or your own adapter.

Changes should explain the concrete problem and resulting behavior, name any schema/compatibility change and include relevant verification. Run scripts/harness.ps1 for normal code changes; scripts/verify-process.py for process transport changes; scripts/verify-all.ps1 for a full release check. Compiler failures and timeouts do not count as killed mutants. Preserve unmodified upstream fixtures and their licenses.

Commits attributed to Codex document AI-authored work. Contributors should disclose material AI assistance and review the resulting code. Only a participant can sign off their own understanding and complete the competition's human/account steps.

## Streaming regressions

Start with a synthetic, shareable input. Include the decoder revision, observed stable fields, original and reduced byte offsets, limits, seed, the old and repaired results and whether the check was exhaustive. Run the public example and the independent properties before proposing a new normalization rule. Please distinguish a simulated bug from a real decoder regression and state if anyone independently replayed it. The [verification guide](docs/VERIFICATION.md) lists exact commands. Raw reports can contain complete payloads. Review all fields before sharing.
