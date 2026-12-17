# MoonProbe

在同一段 JSON 上，整段调用成功，分块之后也可能悄悄丢掉事件。MoonProbe 帮助流式解析器、工具调用 SDK 和协议库维护者复现这类故障。它把原文和字节切点一起保存，比较状态码、已提交事件和最终值，再将失败缩减为可放进回归测试的输入。

**本地开发版**基于 [0.3.1 的公开源码](https://github.com/3518936226-afk/MoonProbe/tree/95a6278db6f183f161b6f74abe176eb7f0c18650)。本轮新增的 `stream` 包和旧引擎修复尚未发布。线上 `moon add 3518936226-afk/moonprobe@0.3.1` 仅能获得原有引擎。以下命令在本地开发源码根目录执行。

**一分钟复现**　双击配套文件 `MoonProbe-Demo.html`，在 `a` 后取消切分，再点击「还原反例」和「在候选版回放」。页面会在本地执行五份 MoonBit 编译程序，按页加载案例，无需安装 Node、启动服务器或连接网络。[演示步骤和边界](docs/DEFENSE.md)

想在终端复现时，解压配套的 MoonProbe-Node.zip，直接运行 `node demo.mjs` 或双击 Try.cmd。只需 Node.js 24.20.0。[独立命令行使用说明](scripts/capsule/README.md)可帮助接入自己的数据。

只有库归档时请阅读 [离线消费者接入示例](README.mooncakes.md)。它不要求下载同号注册表版本。拿到完整源码后，可先用 `python -B scripts/check-evidence.py` 核对本轮证据。两种包都没有内置编译器。

## 三十秒了解一个失败

使用 [锁定工具链](toolchain.lock.json) 中的 MoonBit RC1，先运行无需外部依赖的示例。

~~~sh
moon run examples/stream --target wasm-gc
moon test engine stream --target wasm-gc --deny-warn
~~~

示例故意让错误解码器分块读取 `{"x":"雪"}`。首行 `"status":"FAIL"` 是预期发现，切点缩至 `[7]`。示例还会确认原始输入和缩小反例均能触发问题，保留完整字节后再解码的版本在两种计划下均通过。正常示例进程退出 0。试用[示例源码](examples/stream/main.mbt)时，把回调替换成自己的增量解析器。

~~~moonbit
import {
  "3518936226-afk/moonprobe/stream",
}
~~~

回调接收原始 Bytes 和递增的字节切点，每次创建新解析器。返回 `{code, value, events}`。调用 `@stream.check(data, observe, json_mode=true)` 搜索，当 `r.status == "FAIL"` 时保存 `r.to_json().stringify()`，改动解析器后用 `@stream.verify_witness(saved, updated_observe)` 回归。仅当 `status == "PASS"` 时，原始计划和缩小反例才都恢复一致。输入可为 2–4096 字节。检查错误结果是否一致时保留默认二进制模式，JSON 模式只接受完整 JSON。

## 不管怎样分片都答错怎么办

先运行 `moon run examples/reference --target wasm-gc --frozen --deny-warn`。这个[合成示例](examples/reference/main.mbt)漏掉了最后一行。31 种非空切分均与整段一致，独立参考却发现少记一条。反例缩成 `"o\ne"`，去掉全部切点后依然失败。[English quickstart](REFERENCE-EN.md) 也给出了外部消费者的本地工作区配置。

[RepairStream 的历史问题](integration/repair-reference/)展示了分片一致性的盲点。对一条 81 字节的输入，整段和 128 份分片计划都返回相同的待定状态。独立的语义规则要求此时已稳定。`Reference.compare` 找到不需要任何切点的 71 字节反例，修复前回放失败，上游修复和固定的 0.5.0 版均通过。试用包中执行 `node repair-demo.mjs` 可复现三版对照。

当已有可信规格时，调用 `@stream.Reference::new("my-rule/1", expected, domain=allowed)`。用 `spec.compare(data, observe)` 对照整段，或提供 `cuts` 检查一组指定的切点。格式 2 的失败报告由 `spec.verify` 回放。详见[参考模型、适用条件和最小性](docs/REFERENCE.md)。还可查看 [SSE 断流状态](integration/sse/)的独立验证。

运行昂贵的解析器前，用 `spec.exact_budget(data, cuts=[2])` [估算精确缩减成本](docs/EXACT.md)。也可以在离线包中运行 `node stream-cli.mjs budget reader.mjs embedded.bin --cuts 2`。维护者可从 [SSE 两项历史回归](integration/sse-history/)或[独立的 MoonStream 测试文件](integration/preview/review/previews_test.mbt)开始复验。

## 接入异步读取

已经使用 `async` 的 MoonBit 项目可以调用 `@stream.start_check(data).run_async(observe)`。回调按切点喂入数据，可在任意一次读取时暂停。用 `@stream.start_verify(raw).run_async(observe)` 同时回放两份失败输入。回调抛错和任务取消都会中断检查。已有同步代码可继续使用原接口。

- [JSON Lines](integration/jsonl/) 接入官方库，检查跨行、跨字节、EOF 和读错误。首次执行 `python -B scripts/verify-jsonl.py --out work/first-read` 需要上游 Git 对象。
- [消息队列](integration/frames/) 演示在长度头与正文之间切开，取消正在阻塞的检查并核对另一条任务是否受影响。
- [异步接入指南](docs/ASYNC.md) 给出 Node 的 `--async` 命令、超时范围、信号与失败记录。试用包内含一个可直接运行的 Web Streams 示例。

## 完整字符串通过，显示到一半却不一样

用 `"a\u1234"` 作输入，锁定的 MoonStream 对完整文档的所有 256 种切法都通过。改用 `@stream.check_prefixes`，第 53 个方案出现不同预览。缩减后只剩 `22 61 5C` 三个字节。在 a 后面切开，预览显示 a。整段送入，看不到 a。两者均报告输入未完成。[四种切法和独立复验](integration/preview/)记录了这个尚未经上游确认的差异。

| 你的问题 | 调用 |
|---|---|
| 只改变分片，最终事件或结果会变吗？ | `@stream.check(data, observe)` |
| 读取提前结束，预览还一致吗？ | `@stream.check_prefixes(data, observe)` |
| 想在较小预算内覆盖任意两个切点的组合 | `@stream.check(data, observe, pairwise=true, limit=16)` |
| 第三方库只接受字符串片段 | `@stream.text_chunks(data, cuts)` 保留跨块 Unicode 码点和空片段 |
| 升级后原始输入与缩小反例都恢复了吗？ | `@stream.verify_witness(raw, observe)`。只对 FAIL 记录调用 |

首次用 `python -B scripts/stream-lab.py` 构建开发缓存并执行回归。之后可用 `pwsh -NoProfile -File scripts/demo-stream.ps1 -Offline -Preview` 离线复验三个案例。运行要求见[验证指南](docs/VERIFICATION.md)。

## 真实案例与 CI

[上游历史问题](https://github.com/vercel/ai/issues/15865)发生在 Unicode 转义尚未收齐时。完整结果正确，中途预览却暂时不可解析。以下命令需要 Node.js 24.20.0、PowerShell 7 和锁定的 MoonBit。初次下载两份固定版本源文件并核验 SHA-256。后续可加 `-Offline`。

~~~powershell
pwsh -NoProfile -File scripts/demo-stream.ps1
~~~

40 字节输入缩为 `{"a":"\u1234"}`，只保留第 11 字节后的一个切点。修复前该反例失败，修复后通过。另有[独立 MoonStream 消费者](integration/moonstream/)通过原有 engine 生成测试输入并核对完整叶事件。[RepairStream 消费者](integration/repair/)回放每轮预览补丁，[三个历史版本](integration/repair-history/)检验完整对象的稳定性检查点。这些集成在本地执行，尚无外部采用记录。

- [运行自己的适配器，了解预算、退出码和支持边界](docs/STREAM.md)
- [独立复现全套验证](docs/VERIFICATION.md) · [原始证据](evidence/december/) · [性能实验](docs/BENCHMARK.md)
- [真实缺陷及回归](docs/BUG_JOURNAL.md) · [设计背景与长期计划](docs/ECOSYSTEM.md) · [版本记录](CHANGELOG.md)
- [离线演示](docs/DEFENSE.md) · [开发与复核记录](docs/AI_WORKFLOW.md) · [贡献方式](CONTRIBUTING.md)

本地源文件适配器会执行代码，只运行你信任的模块。反例中有完整原始数据和可能敏感的观察值。默认测试全程使用公开或合成输入。

## 每次改动后重放旧故障

在 Node 试用包中可一次检查多份记录。下面以同一适配器的两份已知失败为例，输入文件的生成方式见[试用包](scripts/capsule/README.md)与[英文 CI 示例](scripts/capsule/REGRESSION-EN.md)。

~~~sh
node regression.mjs fixed.mjs --split part.json --reference model.json
~~~

文件不可读或某个案例超时后，其他输入仍会继续重放。输出每份记录的编号、文件名和结果，退出码非零应阻断自动发布。摘要不包含原始输入。请仅运行经过审阅的本地适配器。

## 原有契约测试

`engine` 提供有限 JSON Schema 子集、生成、输出校验、反例缩减和历史回放。使用 `moon run examples/library --target wasm-gc`，预期输出 `{"failed":0,"passed":16}`。重复验证时先 compile_schema 再 validate_ir。参见[原有接口示例](README.mooncakes.md)、[支持范围](docs/support-matrix.md)和 [Windows CLI](README.windows.md)。

Apache-2.0 · [来源说明](THIRD_PARTY_NOTICES.md) · [贡献指引](CONTRIBUTING.md)。
