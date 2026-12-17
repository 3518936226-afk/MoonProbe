# Reproduce the downstream tests

These examples exercise two third-party parsers through adapters maintained in this repository. Their presence does not imply upstream adoption.

| Goal | Start here | What the test checks |
| --- | --- | --- |
| Test a push parser | [JSON Lines test](jsonl/partition_test.mbt) | Feed borrowed byte views to a fresh scanner. Verify exact record bytes, offsets, line order, limit recovery and EOF against an explicit oracle. |
| Exercise a pull reader | [CSV driver](csv/main.mbt) | Simulate legal short reads with a real `ByteSource`. Include all records delivered before a parser error in the observation. |
| Separate multiple cuts from single splits | [Control](single/control_test.mbt) | Check the whole fixture and every individual boundary with ordinary MoonBit assertions. |

## One command from the MoonProbe root

Use Git, Python 3.11+ and the MoonBit 1.0.0 RC2 toolchain. The script uses the selected `moon` on PATH. The default target is JS. Use a new output directory each time.

~~~sh
python -B scripts/verify-downstream.py --out work/downstream-first --target js wasm-gc wasm
~~~

The [script](../../scripts/verify-downstream.py) builds the current package, fetches five exact Git commits, checks tree IDs, copies only the necessary packages to isolated workspaces and calls `moon` with frozen resolution. It runs MoonBit code from the pinned projects. Review those sources before running. No global dependency installation or mutation of an upstream checkout is required. Linux CI includes native. The Windows MinGW runner uses a separate native harness for MoonProbe.

For an offline rerun, retain `work/downstream-cache` and the package from the first run.

~~~sh
python -B scripts/verify-downstream.py --offline --archive work/downstream-first/package/publish/3518936226-afk-moonprobe-0.4.1.zip --out work/downstream-again
~~~

The archive must match the current source. Inspect `summary.json` and the logs in the output directory. In this benchmark the old CSV implementation must reproduce the known differences. A compiler error, changed failure type or timeout cannot count as a successful negative control.

## 为什么同时检查分块和业务预期

[mooncsv 0.1.0](https://github.com/moonbitstack/mooncsv/tree/6035bc2da7fdb609e077669590309bc6e6918faf) 的拉取式读取器在一次读取内先遇到完整行、再遇到不合法引号时，可能丢失已完成的行。用十六进制 `61 0a 62 22` 并关闭表头。块长 1、2、3 时先读到 `a`，再得到第二行第二列错误。块长 4 时首次读取就报错。MoonProbe 从 14 字节的合成输入缩减到这四个字节和切点 `[3]`。

还要检查 `68 0a 78 22`。启用表头时，原版所有切法都漏掉了本应先返回的 `h`。这条输入的切分检查通过，独立预期失败。验证器用手写表格核对行号、各字段原始字节和错误位置，不用同一解析器生成预期。

| 每个后端 | [上游原版](https://github.com/moonbitstack/mooncsv/commit/6035bc2da7fdb609e077669590309bc6e6918faf) | [修复候选](https://github.com/moonbitstack/mooncsv/pull/1) |
| --- | ---: | ---: |
| 输入数 | 10 | 10 |
| 出现分块差异的输入 | 5 | 0 |
| 至少一种块长不符合独立预期的输入 | 6 | 0 |
| 实际检查的非空切分 | 5,138 | 13,520 |
| 逐一核对的固定块长 | 72 | 72 |

遇到第一个稳定差异时停止搜索，因此两列实际切分数不同。多条输入可以触发同一种原因。这些数值不能相加作为独立缺陷数。候选补丁不改变外部依赖或公开签名。对于已报告的语法错误，后续拉取结束，是否采用这项行为由上游决定。

## JSON Lines 的对照实验

[jsonl-inspector](https://github.com/bingchen10086/jsonl-inspector/tree/fd9724e07c16b0fdcbe85db0fbb6acff899aad26) 已有 15 项模块测试。新的独立测试在 13 字节内同时包含双字节字符、恰好达到长度上限的记录、CRLF、超长行和没有换行符的末行。每次从头创建扫描器，核对事件及有效和无效行数。原版通过全部 4,095 种非空切分。

负对照仅在临时副本里改变一条条件，让单独成块的 CR 错误地占用行长额度。原有测试、整段和所有 12 个单切点都通过。组合检查检出首条事件有误，切点缩为 `[4,5]`，刚好把 CR 隔开。**这是模拟回归，未在该项目原版发现此错误。**

## Run the proposed changes as submitted

The [CSV PR](https://github.com/moonbitstack/mooncsv/pull/1) includes standalone regressions using existing upstream imports. The [JSONL PR](https://github.com/bingchen10086/jsonl-inspector/pull/1) adds an optional module using the published MoonProbe 0.4.0. To exercise those exact revisions separately from the current package, use Node 24, the RC2 SDK, Git and Python 3.11+ with network access.

~~~sh
moon update
python -B scripts/verify-proposals.py --out work/proposals-first --target js wasm-gc wasm
~~~

The [record](../../evidence/releases/0.4.1/proposals.json) contains both tree IDs and commit IDs. The runner expects the original CSV source to fail two new tests before applying the proposed change. It checks all original JSON Lines files, all 24 packaged files and the contents of the test-only registry dependency. These checks run in our repository. The maintainers decide whether to adopt any change.

To export a test for a single read plan, use [the offline CSV lab](../csv-lab/README.md).

## In your own repository

Start with the [test-only import](jsonl/moon.pkg) and replace the scanner callback. If the production module must remain free of additional dependencies, keep the check in its own nested module. For a test under `tests/partitions/` with the library at the repository root, put `members = [".", "../.."]` in the test directory's `moon.work`. Declare both the root module and MoonProbe in that directory's `moon.mod`. A local `.moonignore` containing `*` excludes the check from the parent package. Ignore `/_build/` and `/.mooncakes/` in the local `.gitignore`. Verify the published file set with `moon package --list` before distributing.

For a stable regression include the fixture, decoder revision, target and expectation. Avoid submitting confidential inputs. The compact assertion omits data and observer text. A full report or an exception raised by your adapter can contain them.
