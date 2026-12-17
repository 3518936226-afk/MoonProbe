# MoonProbe 0.4.0 · 可复核记录

[源码清单](sources.json)覆盖发布库、文档试跑脚本和下游适配器。运行 `python -B scripts/check-evidence.py` 可检查这些文件，同时按原始摘要复验[此前快照](https://github.com/3518936226-afk/MoonProbe/commit/60e1b283ab6a90477a65cbbca503918fda8248ed)的 238 项输入、324 项记录。已改动的历史输入单独保存在 [preserved-inputs.json](../../december/preserved-inputs.json)。此前快照的基准与测试计数只适用于对应版本。校验值可以检出意外改动，无法证明作者身份。

## 发布前的本地复验

| 对象 | 核对内容 |
| --- | --- |
| [纯库](guide.json) | 在解压后的独立包中用 Windows x64、RC2 分别运行 JS、Wasm-GC 和 Wasm，每个目标 105 项通过。对七段 README 代码执行真实消费者试跑，其中异步入口使用 JS。在每个块开始时把偏移归零，三个目标都必须真正执行到事件差异并报告切点 `[2]`。编译失败不会计入。 |
| [离线演示](defense.json) | Edge 断网验证 9 次布局，零 HTTP 请求、零页面错误。3 份导出与独立重放的输入逐字节相同。用 `python -B scripts/check-evidence.py 路径/MoonProbe-Demo.html` 区分本次发行版与旧快照。 |
| [实际消费者](downstream.json) | 在三个目标运行相同的 Git 提交和公开合成输入。CSV 原版有 5 条输入出现分块差异，另有 1 条在所有固定块长下都漏掉表头。候选版 10 条输入无差异，语义预期全部通过。 |
| JSON Lines 对照 | 原始扫描器 15 条测试通过。新增 13 字节用例覆盖所有 4,095 种非空切分。只在临时副本中模拟单独 CR 误判，多切点测试能检出，见 `simulated`。 |
| [预览用例](https://github.com/trail-it/moonstream/issues/1) | Windows 下 RC1、RC2 分别在三后端运行。原有 116 项通过，加入问题中的测试后只有新增测试失败，本地候选通过 117 项。维护者尚需确定行为契约。 |

重放方法见[下游指南](../../../integration/downstream/README.md)。记录中的 `archiveSHA256` 标识用于本次试验的具体 ZIP，`semanticSHA256` 是对按键排序的案例结果重新编码后求得的摘要。GitHub 工作流会重新打包，归档元数据可能不同。每次运行都会核对[发布路径和各文件 SHA-256](archive-files.json)。按文件名排序，将摘要表编码为无空格的 JSON 再计算 SHA-256，得到 `contentSHA256`，便于跨系统检查。所有输入为合成数据或公开源代码。

## 证据边界

[CSV 修复提案](https://github.com/moonbitstack/mooncsv/pull/1)和[预览报告](https://github.com/trail-it/moonstream/issues/1)均公开披露 AI 协助。提案、模拟故障和由 MoonProbe 发起的测试不计为外部开发者的采用。Linux 与 Windows 的远程执行请直接查看 [Actions](https://github.com/3518936226-afk/MoonProbe/actions)。
