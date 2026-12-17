# 用 MoonProbe 回放 RepairStream 的增量补丁

在一段工具调用参数还没结束时，界面经常需要更新局部预览。假设先读到 `{"amount":1`，追加 `e` 后，修复器可能暂时拒绝给出预览。再追加 `3}` 时，下一组补丁必须能从上次成功的预览继续应用。只看最后的完整文档会漏掉中途的补丁错误。

本例用 [ZSY2221/json_repair 0.5.0](https://github.com/ZSY2221/moon_json_repair/tree/d86e9b197ee3da89a16e0fbb3afd8b386c1ffee4) 的公开 API 做本地集成。上游采用 Apache-2.0，本目录不分发其源码。尚未获上游采用或第三方确认。

## 复现

使用仓库锁定的 MoonBit 1.0.0-rc1+3c0520448、Node 24.20.0、Python 和 Git。在 MoonProbe 根目录执行以下命令。输出目录需为新路径。首次运行按固定提交获取 Git 对象并存入 `work/stream-cache/json_repair.git`，再运行可离线复验。

```sh
python -B scripts/verify-repair.py --out work/repair-first
python -B scripts/verify-repair.py --out work/repair-offline --offline
```

已有上游 Git 仓库时，首次运行可加 `--source <本地仓库路径>`。脚本核对提交对应的根树 `700c604c275cb9ef7d36bcdcfa15012db794d07a`，不使用本地未提交修改。每次使用全新工作区，检查格式和两个后端的完整计数。输出目录保留 `inputs.json`、各步骤的原始输出和退出码，以及 `summary.json`。脚本标准输出为一行，包含下方消费者结果以及上游和工具链版本。

也可按下表手工组装工作区。本地 MoonProbe 源码含新增的 `stream` 包，线上 0.3.1 尚无该包。

| 路径 | 内容 |
| --- | --- |
| `probe/` | 本版 MoonProbe 的 `moon.mod`、`engine/` 和 `stream/` |
| `upstream/` | 上述固定提交根目录除测试文件外的 `*.mbt`、`moon.mod`、`moon.pkg`、`README.md` 和 `LICENSE` |
| `consumer/` | 本目录 |
| `moon.work` | 一行 `members = [ "./probe", "./upstream", "./consumer" ]` |

在临时目录运行以下命令。上游旧 API 在 RC1 下有弃用警告。常规 Wasm 不在上游声明的依赖目标中，Native 未在本例验证。

```sh
moon fmt consumer --check
moon run consumer --target wasm-gc
moon run consumer --target js
```

在 Windows 上，Wasm-GC 和 JS 的结果相同。断言失败会导致进程非零退出。

```json
{"consumer":"ZSY2221/json_repair@0.5.0","seed":20261213,"cases":10,"checked":583,"repaired":4,"rejected":2,"frames":226,"refusals":11,"recoveries":3,"injected":{"cuts":[2],"fault":"snapshot"},"status":"PASS"}
```

## 结果怎么读

- 10 条输入覆盖嵌套值、空键、JSON Pointer 中的斜杠和波浪号、UTF-8 多字节字符、转义代理对、BOM、超出双精度精确范围的整数、截断及重复键等。4 条终态需要修复，2 条按预期拒绝。每条最多测试 64 种非空切分，共 583 种，另做整段对照。
- 每种切分使用新的流实例。按物理字节切分，解码器可能交出空字符串。每次推送后，把预览与对**当前完整前缀**调用 `repair` 的结果比对，再取补丁。若二者均拒绝且错误相同，保留上次快照。若成功，从消费者维护的快照开始应用补丁，初值为 JSON null。核对旧快照未变，新快照与预览值一致。最后核对 `finalize` 与整段修复。
- `frames`、`refusals`、`recoveries` 只统计额外的逐字节回放。226 次成功，11 次临时或最终拒绝，其中出现 3 段从已有快照经历拒绝再恢复的过程。计数包含跨字符时的空文本推送。
- `injected` 是本地适配器的阳性对照。对 `[12]` 在字节偏移 2 切开，故意丢弃第二批最后一个补丁，检测器必须缩减到单一切点 `[2]` 并回放出快照错误。未据此认定上游存在缺陷。

批处理修复和补丁应用均由同一上游库提供。独立的 MoonBit 核心 JSON 解析器只核对已修复文本能严格解析、与返回值一致且保留数字拼写。快照按本语料的序列化顺序比较，未验证所有等价键顺序或修复是否符合业务意图。
