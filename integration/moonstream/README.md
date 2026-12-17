# 用 MoonProbe 检查 MoonStream 的分块行为

这是一个独立的 MoonBit 可执行模块。它通过公开 API 驱动 [MoonStream 0.1.1 的核心解析器](https://github.com/trail-it/moonstream/tree/16926f17d9ca20920cde2ffbb94e3f97da7c00de/core) 并复用 MoonProbe 的输入生成器。示例由 MoonProbe 维护，尚无上游采用或独立开发者复核的证据。双方源码均为 Apache-2.0，上游源码未打包在此目录。

## 独立复现

使用仓库锁定的 MoonBit 工具链。当前已发布的 MoonProbe 0.3.1 没有 `stream` 包。这里的 `moon.mod` 通过工作区选中本地源代码，不能只安装同版本的线上包。准备一个空的临时目录，在其中放置以下文件。

| 位置 | 内容 |
| --- | --- |
| `probe/` | 这个版本的 MoonProbe 的 `moon.mod`、`engine/`、`stream/` |
| `upstream/` | 按上方固定提交取出的 MoonStream `core/` 目录内容，含其 `moon.mod` |
| `consumer/` | 本目录 |
| `moon.work` | 一行 `members = [ "./probe", "./upstream", "./consumer" ]` |

在临时目录运行以下命令。使用上游未经修改的源码时，RC1 对上游旧版 `derive` 写法会发出弃用警告。

```sh
moon fmt consumer --check
moon run consumer --target wasm-gc
moon run consumer --target wasm
moon run consumer --target js
```

在 Windows、MoonBit 1.0.0-rc1+3c0520448、Node 24.20.0 环境，三个目标的标准输出都为下列一行。检查不符时进程非零退出。Windows 下同一工具链的标准 `native` 构建受限于 MSVC 运行时要求，这三条命令不依赖该构建。

```json
{"consumer":"trail-it/moonstream@0.1.1","seed":20261213,"cases":28,"generated":16,"accepted":21,"rejected":7,"leaves":28,"checked":2152,"covered":560,"injected":{"kind":"EVENT_COUNT","event":1,"cuts":[3,4]},"status":"PASS"}
```

## 判定依据

- 12 条手写样例涵盖空容器、易混淆的路径、64 位大整数、数字词法、UTF-8 和转义代理对、截断、重复键、非法转义及错误编码等。另用与 `examples/echo.json` 相同的契约生成 16 条。参数不符合工具契约也可能是合法 JSON。
- 对原始字节独立进行严格 UTF-8 解码和 `@json.parse`，拒绝重复键并保留数字拼写。遍历参考树，以有类型的键和下标记录每个叶值。启动另一个 MoonStream 解析器整段读入，核对成功文档的原文、字节数及按顺序输出的所有 `ValueComplete`，含 `finish()` 返回的事件。这样能发现每次分块都同样出错的解析结果。
- 每次改变切点均使用新解析器。固定种子 20261213，每条最多比较 96 种非空切点计划。其中 `checked` 累加所测计划数，`covered` 累加各输入中至少出现一次的不同内部字节位置。它们不包含整段对照和注入故障，不代表穷举所有组合。
- 拒绝的 7 条包含 2 条未完成和 5 条非法输入。完整性由固定样例区分，参考树只判定能否解析。对抛错的输入比较同一解析器在不同分块下的完整诊断。抛错的那次 `feed` 不返回事件，先前部分批次的交付数量可能随切点变化，因此丢弃这些部分事件。未完成但未抛错的输入仍比较已交付的叶值。未检查 `StringDelta` 的批次数、事件时间或区间。
- 单列的 `injected` 是**人工注入的阳性对照**。在 `["雪",1]` 中，将“雪”的三个字节切成三段时，测试适配器故意丢掉最后一个叶值，完整文档保持不变。检查器必须缩减至字节偏移 `[3,4]` 并回放定位到从零计的第 1 个事件。它验证检测器的灵敏度，不能记为 MoonStream 的缺陷。
