# MoonProbe 离线试用

此开发快照已在 Windows x64、Node.js 24.20.0 运行。将整个目录解压后，双击 Try.cmd 或在此目录执行 `node demo.mjs`。全程无需安装 npm 包、MoonBit SDK、Python 或下载数据。演示程序不需要网络、模型或 API 密钥。`node demo.mjs --json` 提供机器可读的单行输出。

## 看懂结果

1. [MoonStream 固定版本](https://github.com/trail-it/moonstream/tree/16926f17d9ca20920cde2ffbb94e3f97da7c00de/core)读取完整字符串的 256 种方式都通过。允许提前结束后，工具找到了相同前缀的预览差异。原始消费者输出 FAIL 表示成功复现。
2. 候选副本在解出完整字符后记录其字节结束位置，在块末、闭引号时使用同一刷新逻辑。它实际回放旧记录并检查所有前缀。候选修改尚未获上游确认。[上游讨论](https://github.com/trail-it/moonstream/issues/1)说明了需要明确的行为。两份消费者均由 MoonBit 编译，位于 compiled。[复验方法](https://github.com/3518936226-afk/MoonProbe/tree/v0.4.0/integration/preview)对应本次发行版。
3. [Node.js #67561](https://github.com/nodejs/node/issues/67561) 使用本机的 TextDecoder 运行。其他版本可能已经不再复现，程序会报告实际结果。对照解码器仅移除整个流最开头的一个 BOM，保留后续同码点。
4. 同一笔金额还会经过 Node.js 的 Web Streams API。`web-reader.mjs` 按计划向 `ReadableStream` 逐块交付字节，通过 `TextDecoderStream` 异步取回文本，再与整段解码对照。受影响版本中，前两个字节 `E2 82` 单独到达，随后交付 `AC EF BB BF` 时，解码器可能把欧元符号后的 U+FEFF 当作开头签名丢弃。同步和异步示例展示的是同一种解码问题。

5. 修复前的 RepairStream 在同一条输入的不同分片上都返回相同的待定状态。独立参考要求标记正文已稳定。回放原始和缩减后的输入，就能区分旧实现与上游修复版。详见配套源码的 integration/repair-reference/README.md。

## 同步检查与重放

在当前目录逐行执行。witness.json 须为新文件。使用锁定的受影响运行时，前三个进程的预期退出码为 1、1、0。

~~~sh
node stream-cli.mjs check reader.mjs amount.bin --out witness.json
node stream-cli.mjs replay reader.mjs witness.json
node stream-cli.mjs replay fixed.mjs witness.json
node reader-test.mjs
~~~

amount.bin 在六字节触发串后加上数字与换行。错误实现会留下切点和缩小后的字节。embedded.bin 只保留触发串。若当前默认实现已经通过，不会产生可重放的失败。`--out` 不覆盖已有文件。输出包括 Base64 原始输入和观察值，避免共享敏感记录。

## 异步检查与交叉重放

先完成上面的同步示例，再运行以下命令。另选一个新文件保存异步证据。在 Node.js 24.20.0 下，前五步的预期退出码依次为 1、1、0、1、1。第 4、5 步交叉重放时，是否使用 `--async` 取决于当前加载的适配器。其他运行时如果没有发现差异，可跳过对应报告的重放。

~~~sh
node stream-cli.mjs check web-reader.mjs amount.bin --async --out web.json
node stream-cli.mjs replay web-reader.mjs web.json --async
node stream-cli.mjs replay web-fixed.mjs web.json --async
node stream-cli.mjs replay reader.mjs web.json
node stream-cli.mjs replay web-reader.mjs witness.json --async
node stream-cli.mjs prefixes web-fixed.mjs embedded.bin --async --limit 64
node web-test.mjs
~~~

`reader-test.mjs` 与 `web-test.mjs` 都用手写的预期文本核对 12 个样例、共 2,529 种分片。锁定版本下，同步和异步默认 BOM 策略均有 229 种分片与预期不符。两个本地对照都通过这批检查。它们让解码器保留全部 U+FEFF，仅在收到首个非空字符串时处理一次前导签名。

## 接到自己的流式程序

复制 reader.mjs 作为适配器，导出同步的 `observe(bytes,cuts)`，必要时导出返回布尔值的 `domain(bytes)`。每次调用都要重新构造被测对象。切点是从 1 开始的内部字节位置，空数组表示整段。观察结果必须是 `{code, value, events}`，两个字符串和一个字符串数组。只比较应该跨分片相同的内容。单次输入为 2 至 4,096 字节。

异步版本可参考 `web-reader.mjs`。在 `check`、`prefixes` 或 `replay` 中加上 `--async`，并让 `observe(bytes,cuts,signal)` 返回解析为观察结果的 Promise。输入范围判断 `domain(bytes)` 始终同步。使用 `signal` 停止正在等待的操作并释放资源。异步命令默认等待 30 秒，`--timeout-ms` 可设 1 至 600,000 毫秒。计时包括工作线程启动、适配器加载和观察。主线程拒收超时结果，通知子线程取消，最多留 100 毫秒给协作清理，再请求终止。超时返回 2，不写入报告。进程启动、读写文件和系统调度也会耗时，阻塞的原生调用可能拖延退出。

~~~sh
node stream-cli.mjs check fixed.mjs embedded.bin --limit 16 --pairwise
node stream-cli.mjs prefixes fixed.mjs embedded.bin --limit 64
~~~

check 检查完整输入，prefixes 还检查允许的提前结束位置。`--pairwise` 优先覆盖切点之间的组合，会增加分块成本。check 支持 `--json` 限制输入为完整 JSON。两个模式均允许 `--seed`、`--limit`、`--shrink` 和 `--out`。默认只删切点，提供 domain 或 JSON 模式后允许删字节。前缀搜索命中时文件仅包含失败前缀的记录。

## 与独立参考比较

先运行 `node stream-cli.mjs budget reader.mjs embedded.bin --cuts 2` 可得到 `{"status":"BUDGET","exactBudget":108}`。这里有 63 种不带切点的删除结果和 45 种保留一个切点的结果，已扣除原始计划。这是精确缩减所需的尝试预算，实际尝试可能更少。预查需要加载受信任的适配器模块，随后不会调用解析器、输入域或期望函数。超过 4,096 个候选时返回 `null`。若被测程序调用昂贵，可用 `--shrink 0` 跳过实际缩减。

`compare` 比较一次指定的交付方式。`--cuts` 后列出递增的字节切点，省略时只读整段。适配器额外导出 `reference`，包含带版本的 `id` 和同步函数 `expected(bytes)`，可选 `domain(bytes)` 或 `jsonMode` 用于允许缩减字节。以下命令在受影响的 Node 版本中应依次返回 1、1、0。

~~~sh
node stream-cli.mjs compare reader.mjs embedded.bin --cuts 2 --out semantic.json
node stream-cli.mjs replay web-reader.mjs semantic.json --reference --async
node stream-cli.mjs replay fixed.mjs semantic.json --reference
~~~

分片检查保存格式 1。参考比较保存格式 2，需要显式加 `--reference` 回放。`minimal: true` 表示在允许删除的字节和切点范围内，已找到能保持相同失败签名的最小长度与最少切点。这个结论依赖输入域和回调稳定，不能推广至任意改写后的输入。

| 退出码 | 含义 |
|---|---|
| 0 | 已测范围通过 |
| 1 | 可复现的差异，需要调查 |
| 2 | 输入、配置或回调错误 |
| 3 | 不稳定，或重放出现不同差异 |

适配器是执行在本机的 JS 代码，只能加载可信文件。本工具不隔离进程、不提供网络沙箱。清单校验用于发现意外修改，不构成签名。完整验证、编译和许可说明见配套源码快照与本目录 LICENSES。

## 每次提交后重放多个已知失败

先运行前面的 `check` 与 `compare` 命令，保留格式 1 和格式 2 的失败记录。在新的目录中也可以按以下顺序创建两份测试数据，前两条命令会按预期退出 1。

~~~sh
node stream-cli.mjs check reader.mjs amount.bin --out part.json
node stream-cli.mjs compare reader.mjs embedded.bin --cuts 2 --out model.json
node regression.mjs reader.mjs --split part.json --reference model.json
node regression.mjs fixed.mjs --split part.json --reference model.json
~~~

每次指定一个可信适配器。第三条命令会报告两项失败，第四条对应修复后两项通过。同类记录可以重复指定。批量重放按传入顺序执行，单条文件不可读时仍保留其余结果。异步适配器加 `--async --timeout-ms 30000`，超时按单份记录计算。同步重放每份记录也有独立的进程时间上限。进程间不共享解析器状态。

退出码按优先级分别为 2（有读取、执行或参数错误）、3（失败签名改变或观察不稳定）、1（原故障仍可复现）、0（全部通过）。结果只包含文件名、编号、类别和状态等摘要，不包括见证正文。需要排查时用单个 `replay` 命令查看详情。不要把个人信息写入文件名。自动测试可运行 `node regression-test.mjs --out batch-test`，要求输出目录尚不存在。
