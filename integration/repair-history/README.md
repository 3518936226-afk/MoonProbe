# 重放 RepairStream 早期的检查点回归

工具调用参数可能带有多层 `<think>` 草稿。界面在等待下一块时，会轮询 `status()` 判断已经收到的对象是否闭合。上游曾经修复过一种漏报，嵌套草稿中未闭合的单、双引号干扰了后续正文的识别。本例将[上游回归测试](https://github.com/ZSY2221/moon_json_repair/blob/4e121f8a6c8e22e1ec332841b37c75dec9a6c107/think_bench_wbtest.mbt#L220)的场景缩短，再用 MoonProbe 的公开 API 重放修复前后的差异。

**这里观察的是中途查询状态时漏报完整对象。三版最终修复结果均一致。** 这是上游已修复的历史问题，不能据此声称当前版本仍有缺陷。示例由 MoonProbe 维护，未获得上游采用或独立复核。上游采用 Apache-2.0，本目录不分发上游源码。

## 复现

在 MoonProbe 根目录使用锁定的 MoonBit 工具链、Node 24.20.0、Python 和 Git，给每次运行指定新目录。

```sh
python -B scripts/repair-history.py --out work/history-first
python -B scripts/repair-history.py --offline --out work/history-again
```

首次运行获取固定版本并建立独立的 `work/stream-cache/repair-history.git`。已有包含这三个提交的本地 Git 仓库时，可在首次运行同时指定 `--source <本地仓库路径> --offline`。脚本按提交和根树核验源码，分别组装三个临时工作区，按上游版本改写临时消费者的依赖声明。工作区使用本地 MoonProbe 的 `engine` 和 `stream` 包。线上 MoonProbe 0.3.1 还没有 `stream` 包。

脚本要求 JS 和 Wasm-GC 两个目标的输出完全相同。只在下表的结果和回放均符合预期时，脚本才返回 0 并输出一行 `status=PASS` 的 JSON。

| 上游快照 | 中途 `stable` | `stable_offset` | 搜索和旧报告回放 | 搜索方案数 |
| --- | --- | --- | --- | --- |
| [修复前 588bff8](https://github.com/ZSY2221/moon_json_repair/tree/588bff8468f8f8d57a25f949719940a42b0f52ff) | false | 0 | FAIL | 1 |
| [修复提交 4e121f8](https://github.com/ZSY2221/moon_json_repair/commit/4e121f8a6c8e22e1ec332841b37c75dec9a6c107) | true | 44 | PASS | 128 |
| [固定版 0.5.0](https://github.com/ZSY2221/moon_json_repair/tree/d86e9b197ee3da89a16e0fbb3afd8b386c1ffee4) | true | 44 | PASS | 128 |

## 如何判断

固定输入为 45 字节 ASCII。下方按字符串字面量表示，末尾保留一个换行。

```json
"<think><think>\"\n</think>\n'\n</think>\n{\"\":\"'\"}\n"
```

1. 开启 `ignore_think_blocks`，每次收到非末块时，用 MoonBit 核心的严格 JSON 解析器单独解析约定草稿之后的正文。只有正文已是完整对象才要求检查点准确。本例只在收到第 44 字节、仍需等待末尾换行时满足该条件。这里 ASCII 的 UTF-8 字节数刚好等于上游的 UTF-16 偏移。
2. 每次结束都核对 `finalize()`、同策略整段修复以及独立预期 `{"":"'"}`。整段输入直接结束，没有中间轮询。额外将前 44 字节一次推送并直接读取状态，同样可观察到旧版漏报。切点决定能否在等待期间观察到问题，未改变解析器最终输出。
3. 固定输入内容，只缩减切点。旧版首个逐字节方案暴露漏报，缩减到 `[44]`。另逐一重放 44 个单切点，旧版仅此处命中。修复后及 0.5.0 均无命中。将两目标相同的旧版失败报告保存为 `witness.json`，脚本通过环境变量 `MOONPROBE_HISTORY_WITNESS` 把它交给后两个版本。每个版本都调用 `verify_witness` 核对原方案和缩减方案。

`summary.json` 的 `checked=257` 按单个目标合计三个版本的搜索次数，不含额外单切点重放、缩减和报告复验。结果目录同时保留各工作区的 `inputs.json`、编译运行的标准输出、错误流和退出码。没有穷举全部多切点组合，也未覆盖其他草稿语法。
