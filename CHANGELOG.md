# 版本记录

## 0.6.0 · 读取器契约、故障注入与回放修复

- 修复 `Reference.compare` 在缩减保留原方案时共享切点数组的问题。编辑简化方案后重新保存，回放仍会检查原始失败。已被覆盖并保存的旧报告无法自动恢复原切点。
- 新增 `test_reader`、`PartialRead` 和 `sweep_reads`，用于验证按偏移读取、短读、单次和持续故障。`cut_plans` 可为多个读取器提供相同方案，`locate_boundary` 可定位一对相差一字节的成功与失败切点。
- PR 在 JS、Wasm-GC、Wasm、Native 上检查核心库、14 项变异和下游消费者。版本与清单变更还需核对包内容和教程。

## 0.5.0 · 确定性测试的快速模式

- 新增 `mode=@stream.Quick`。默认仍为 `@stream.Strict`。快速模式只重复有差异的观察，对缩减结果继续复验。
- 普通 MoonBit 分块和回放接受至多 32 KiB。保留前缀及参考模型 4 KiB 和报告 1 MiB 的边界。内部复用已通过检查的前缀，视图回调不再复制不可见的切点数组。
- 贡献者提交只跑核心测试，主分支测试跨后端和真实消费者。发布归档校验与历史证据复核分开执行。

## 0.4.1 · 可见的包文档与可带走的回归测试

- 修复 0.4.0 在 Mooncakes 缺少 README 的问题。补齐模块、两个库和三个示例的标准入口，打包后核对六份文档内容。与 0.4.0 相比，归档内的 MoonBit 源码及包接口保持不变。
- 新增[离线 CSV 实验](integration/csv-lab/README.md)。比较真实读取器和修复提案，导出可放入测试流程的 MoonBit 模块。独立驱动复核每组读取计划和交付结果。
- 直接验证 [mooncsv 修复](https://github.com/moonbitstack/mooncsv/pull/1)和 [jsonl-inspector 可选测试](https://github.com/bingchen10086/jsonl-inspector/pull/1)的提交，检查额外依赖是否进入原包。[复验清单](evidence/releases/0.4.1/README.md)

## 0.4.0 · 流式回归与真实消费者

- 在 0.3.1 的 `engine` 之外发布 `stream`，支持字节分块、预览、反例缩减、语义参考和回放。保留旧版契约接口。更严格的校验与旧语料兼容边界见[引擎修复说明](docs/engine-fixes.md)。
- 新增 `assert_chunks` 和 `Step::run_chunks`。可在 `moon test` 中直接使用借用的字节视图，声明独立预期，要求短输入完整覆盖。失败提示显示缩减后的偏移，省略载荷和事件正文。
- 新增 [CSV 短读与 JSON Lines 消费者](integration/downstream/README.md)、单切点对照、模拟回归和 Linux CI。为 [mooncsv](https://github.com/moonbitstack/mooncsv/pull/1) 提交独立修复，为 [MoonStream](https://github.com/trail-it/moonstream/issues/1) 提交可运行的最小复现。
- 发布归档仅含纯 MoonBit 库、示例、测试与说明。旧的 Windows 命令行发行版单独维护。

## 2026-12-13 · 开发快照

新增离线单文件演示和可选的断网浏览器复验。手动切换切点、比较历史修复和修改缩减预算均在本地完成。支持导出失败见证，并可从源码独立校验演示文件。

相对于 0.3.1 基线新增 stream 包。实现分片调度、状态/事件/值比较、JSON 原字节缩减、重放与 JS 命令行。增加 MoonStream 消费者、Vercel AI 历史对照、独立枚举和变异验证。[技术边界](docs/STREAM.md)

后续增加自动前缀搜索、可选的成对覆盖、跨块 UTF-8 文本适配、原始与缩减反例的双重验证。复现并修正部分修复误判、可变观察值和非法记录通过等问题。新增 MoonStream 前缀差异、RepairStream 现版和历史版本、Node 解码行为与独立消费者复验。注册表上的旧版不包含上述能力。

已有 engine 的一次性 validate 和 legacy_validate 对非法或不支持的 Schema 返回 INVALID_SCHEMA。修复整数采样、含冒号的配对标识碰撞和补充样本超限。回放复用已编译结构。[兼容性记录](docs/engine-fixes.md)

新一轮修复了目标静默丢失、枚举可达性、部分修复误报和适配器污染证据。已有语料会同时回放原始与缩减输入。流式检查加强了观察值稳定性检查，大型 JSON 容器支持成组缩减。源码 ZIP 可通过自身清单识别来源。[本轮复验](docs/VERIFICATION.md)

新增[一次性步骤与异步观察](docs/ASYNC.md)，同步路径复用同一个 MoonBit 实现。JS 支持等待 Promise 和主动取消，Node 命令行增加 `--async` 与 `--timeout-ms`。修复事件数组提前回收及超时结果误判。新增长度帧队列、JSON Lines 和 Web Streams 检查。失败记录仍为格式 1。

新增独立参考接口、格式 2 记录和小规模精确缩减。格式 1 继续按原方式重放，两个版本的参考对象不同。Node 增加 `compare` 和 `replay --reference`。固定版本的 [RepairStream](integration/repair-reference/) 与 [SSE](integration/sse/) 分别复验稳定检查点和重连状态。离线包支持三个历史版本实时对照。原生变异检查可并行，并逐条比对测试身份。

沿用基线模块和旧引擎报告版本号以验证原有消费者。新增证据使用 Git 基线和源码摘要区分。对外发布前统一新版本、报告标识及兼容性说明，本地包不能覆盖线上同号包。

## 历史

- [0.3.1](https://mooncakes.io/docs/3518936226-afk/moonprobe@0.3.1) 提供独立 engine 包与示例。
- [早期 Windows 版本](README.windows.md) 包含进程调用、语料回放和离线工具演示。

### 按可达结果估算预算

- `Reference::exact_budget`、JS 的 `exactBudget` 和命令行 `budget` 在执行回调前预测精确搜索需要的尝试数。原始格式 1 继续使用原算法，格式 2 沿用原签名与回放语义。相同输入、预算下，格式 2 的缩减结果、尝试次数及最小性标志可能变化。
- 计数并生成不同的字节和切点组合，达到前缀数量下界时按需生成。增加公开接口上的三后端全候选对照。固定字节且切点不可删的情况可能更贵。
- 两种格式共用输出上限，避免库产生无法回放的超长失败。新增两个早期 SSE 回归、免依赖的 MoonStream 新增测试、外部参考消费者示例和可中断重试的安装器。
