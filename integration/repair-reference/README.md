# 分片一致，检查点仍可能有误

界面在收到完整正文后、调用 `finalize()` 前轮询 `RepairStream.status()`。如果整段和分片都漏掉了同一个闭合对象，单靠分片一致性无法发现问题。

本例直接使用[上游回归测试的第一条输入](https://github.com/ZSY2221/moon_json_repair/blob/4e121f8a6c8e22e1ec332841b37c75dec9a6c107/think_bench_wbtest.mbt#L203-L226)，末尾没有换行。与[中途轮询示例](../repair-history/README.md)相比，本例把观察位置固定在最后一个右花括号之后。每种计划只在该位置读取一次状态，随后另行检查最终 JSON 与原文中的对象完全相同。

## 如何独立确定期望

启用 `with_ignore_think_blocks(true)`，保留原文前 63 字节的嵌套草稿。按[上游的闭合规则](https://github.com/ZSY2221/moon_json_repair/blob/4e121f8a6c8e22e1ec332841b37c75dec9a6c107/README.md#L197-L199)，两个关闭标签各自独占一行，后续同类引号都不能构成草稿字符串的合法结束边界。

域函数用 MoonBit 核心库独立解析正文，只允许形如 `{"[a-z]*":"'[a-z]*"}` 的严格 JSON 对象。这里的 `[a-z]*` 代表零个或多个小写 ASCII 字母。正文里第一个双引号和第一个单引号之后都只能出现小写字母或双引号，所以缩减不会破坏上述条件。缺少单引号、对象未闭合或带末尾空白的输入均被拒绝。

参考模型 `overlapping-drafts/1` 因而要求 `stable=true`，并且 `stable_offset` 等于最后一个右花括号之后的 UTF-16 偏移。这个域只含 ASCII，偏移恰好等于字节数。模型不调用上游实现。这条规则仅用于该输入域。

## 复现

在 MoonProbe 根目录使用锁定的 MoonBit 工具链、Node 24.20.0、Python 和 Git。每次运行指定新目录。

```sh
python -B scripts/repair-reference.py --out work/reference-first
python -B scripts/repair-reference.py --offline --out work/reference-again
```

脚本与 `scripts/repair-history.py` 共用按提交和根树核验的 Git 缓存。已有缓存时可直接运行第二条命令。首次离线运行也可添加 `--source <本地上游仓库>`。验证在独立工作区使用本地 `stream` 包和固定的上游库源码，JS 与 Wasm-GC 的报告必须相同。

| 上游快照 | 普通分片检查 | 独立参考 | 原例与缩减例回放 | 两个整段偏移 |
| --- | --- | --- | --- | --- |
| [修复前](https://github.com/ZSY2221/moon_json_repair/tree/588bff8468f8f8d57a25f949719940a42b0f52ff) | PASS | FAIL | FAIL / FAIL | 0 / 0 |
| [修复提交](https://github.com/ZSY2221/moon_json_repair/commit/4e121f8a6c8e22e1ec332841b37c75dec9a6c107) | PASS | PASS | PASS / PASS | 81 / 71 |
| [固定 0.5.0](https://github.com/ZSY2221/moon_json_repair/tree/d86e9b197ee3da89a16e0fbb3afd8b386c1ffee4) | PASS | PASS | PASS / PASS | 81 / 71 |

`@stream.check` 在原例上执行 128 个计划。另对两例分别核验全部 80 / 70 个单切和 3160 / 2415 个双切，逐次与对应整段结果对照。这些实测没有穷举多切分片。[修复前的推送循环](https://github.com/ZSY2221/moon_json_repair/blob/588bff8468f8f8d57a25f949719940a42b0f52ff/stream.mbt#L134-L159)在该策略下逐个单元推进位置和检查点，块边界没有额外转换。对本例未超限的 ASCII 输入，任何分片都会经历相同的状态转移。

`Reference.compare` 从 81 字节、80 个切点出发，缩减至 71 字节、零切点。正文由 `{"answer":"'body"}` 变为 `{"":"'"}`。输出目录的 `witness.json` 保存修复前的格式 2 反例，后续两版原样回放。各目标的 `*.stdout` 记录检查、缩减和双重回放。只有上述差异全部符合预期时，脚本才返回 0 并生成成功的 `summary.json`。

这是已修复的历史检查点问题，三版的最终 JSON 均正确。示例由 MoonProbe 维护，未声称上游采用，也不包含上游源码。
