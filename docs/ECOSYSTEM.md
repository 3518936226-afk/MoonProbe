# 生态增量与外部复验

## 0.4 系列能独立核对的部分

| 对象 | 新增证据 | 当前能够证明 |
| --- | --- | --- |
| [mooncsv](https://github.com/moonbitstack/mooncsv/pull/1) | 14 字节输入缩成 4 字节，一个切点。针对性 PR 含两项只依赖上游已有模块的测试。 | 能定位并验证一项会吞掉早先完整记录的读取行为。上游是否采纳由维护者决定。 |
| [MoonStream](https://github.com/trail-it/moonstream/issues/1) | 三字节未完成前缀在两种切法下产生不同的可见增量。提供不引入任何依赖的测试。 | 两套编译器、三后端重现。未完成输入适用怎样的预览契约仍需确认。 |
| [jsonl-inspector](https://github.com/bingchen10086/jsonl-inspector/pull/1) | 单独测试模块直接引用 MoonProbe 0.4.0，在 13 字节内组合 UTF-8、CRLF、跳过超长行和末行刷新。 | 原版通过 4,095 种非空分块。仅在模拟故障中复现两个切点须同时出现的情况。 |

[下游复验指南](../integration/downstream/README.md)给出运行命令、真实版本和对照方法。这里把维护者合入回归、在 CI 中使用库、正式声明模块依赖分开记录。复现补丁、提交 PR 或运行我们自己的 CI 均不能直接计为对方采用。库归档验证、例程和模拟输入同样不能折算为独立用户。

第三方反馈请附维护者可核对的提交、运行命令、输入公开许可和具体观察。待审状态以链接为准。

## 维护者能带回去什么

- **只需要复现**　[CSV 实验](../integration/csv-lab/README.md)允许在本机查看相同输入的记录、表头和错误位置。点击切点，导出七个文件组成的独立测试模块。若不接受任何额外测试依赖，mooncsv 提案中的两条原生回归仍可单独保留。
- **希望每次改动都复测**　[JSON Lines 提案](https://github.com/bingchen10086/jsonl-inspector/pull/1/files)只新增独立目录下的七个文件。安装 MoonProbe 的成本留给主动运行检查的人。对比前后归档，原模块的 24 个文件内容一致。以合成输入为例，一条断言覆盖 4,095 种切分，维护者仍要定义语义预期和回调。
- **需要先厘清契约**　MoonStream 的最终字符串可以一致，但预览事件不同。尚未确认维护者希望公开哪种预览语义，只提交可运行的问题。先明确承诺再引入依赖。

[复测脚本](../scripts/verify-proposals.py)读取实际提交与目录树，在分离的目录运行两份提案。即使后续分支变化，仍可根据[固定提交](../evidence/releases/0.4.1/proposals.json)判断这里测了什么。后续最值得记录的是维护者是否留下测试、是否愿意让项目依赖这个库，以及维护成本是否可接受。

## 谁会在什么时候用

流式 SDK 作者每次改动转义、缓冲、数字终止或错误恢复时，都要判断同一字节流在不同切点下是否仍能提交相同内容，字节先后保持不变。终态断言看不见中途预览失效。逐条手写切点容易遗漏两个切点必须同时出现的情形，失败后还要重新找出最小触发条件。

- [MoonBit x 的长期需求](https://github.com/moonbitlang/x/issues/130)涉及流式读取，相关[增量解析提案](https://github.com/moonbitlang/x/pull/342)有字符串、数字、转义和结束条件。它接收文本块，接入时要先正确处理跨块 UTF-8。不能把本项目当作其正式测试工具。
- [Vercel AI 的缺陷](https://github.com/vercel/ai/issues/15865)及[实际修复](https://github.com/vercel/ai/pull/16230)说明预览本身需要验证。我们复用了其已修复的历史问题，没有发现或申报新的上游漏洞。
- [MoonBit async 的读取修复](https://github.com/moonbitlang/async/pull/514)涉及缓冲区复用，要求保留历史观察快照。本库使用不可变 Bytes 和复制的事件数组。真实 I/O 所有权、时序和取消仍需另测。

## 查重方法与实际边界

2026-12-13 从 [Mooncakes Git 索引](https://mooncakes.io/git/index) 取到提交 `bfee73a84a704d71b9983e17d7e443c8d247e4b5`。Windows checkout 有两组大小写重名，统计直接读 Git archive。4,436 个模块的末记录中 154 条标为撤回。按名称、描述和源码复核下列相邻方案。记录范围可能遗漏未发布、无描述或其他命名的实现。

~~~sh
git clone https://mooncakes.io/git/index registry
python -B scripts/registry-audit.py registry bfee73a84a704d71b9983e17d7e443c8d247e4b5
~~~

| 项目和证据 | 关系与差异 |
|---|---|
| [MoonStream 0.1.1 测试](https://github.com/trail-it/moonstream/blob/16926f17d9ca20920cde2ffbb94e3f97da7c00de/core/chunk_test.mbt) | 高度重叠于校验目标，已有逐字节、单点穷举和固定种子多段测试。这里新增独立于解析器的计划生成、故障锁定、按原始 JSON 缩减和跨版本重放。本地接入复用其 Parser，未改原代码。 |
| [json_repair 0.5.0](https://github.com/ZSY2221/moon_json_repair/blob/d86e9b197ee3da89a16e0fbb3afd8b386c1ffee4/stream.mbt) | 流式修复、语法检查点和补丁属于被测能力。[本地消费者](../integration/repair/)已分别核对前缀预览、最终结果和补丁折叠。另以旧版与修复版验证状态检查点。 |
| [MoonAPI 0.10.0](https://github.com/bzhangui/moonapi/blob/25d363399bf264fd3dd88b88f5f709d7b05cb6c9/core/stateful.mbt) | 处理 OpenAPI 跨操作状态与序列缩减。这里固定一次调用的原始字节，改变分片方式。 |
| [MoonWitness 0.3.0](https://github.com/hhkaikk/MoonWitness/tree/a709b223c300f12c09bb2057a9924e6e52342963)、[ContractGuard](https://github.com/yyqdbngt/moon-contractguard/tree/eaa192044cea56b9c9f9d01aff10e88b500ea27b) | Schema 包含和兼容性判断属于相邻问题。相同 Schema 也可能因分块出现运行时差异。 |
| [MoonBit QuickCheck](https://github.com/moonbitlang/quickcheck)、[Hypothesis 的重放](https://hypothesis.readthedocs.io/en/latest/tutorial/replaying-failures.html) | 可用通用属性测试自行编码切点。这里预置切点合法性、计划计数、字节偏移重映射、受约束的原文删除和稳定差异签名。没有通用框架优劣的对跑结论。 |
| [mttp_core 的 SSE 测试](https://github.com/gaato/mttp/tree/3673702af9b49f9620257ce3f5a31cfe0e2845ac/conformance/src/sse) | 已有 WPT 投影、切分和结束状态覆盖。这里的增量是可复用预算、前缀检查和独立 Python 语义轨迹。13 份输入各终点的事件、ID 和重连时间与独立模型相同。两个发布版本的解析子树相同，不能算两套实现。 |
| [同名 MoonProbe](https://github.com/wuhaiting321/MoonProbe) | 不同发布者的声明式 HTTP 接口测试工具。安装与引用均使用全名 `3518936226-afk/moonprobe`。 |

[反向依赖记录](../evidence/december/registry.json)只统计每个模块末记录未撤回且 deps 直接声明的边。MoonProbe 和 json_repair 均为 0，MoonStream 有同仓 3 个 SDK 适配模块，jsonl 有 3 个，包括 openseek 与 openseek_tui。这个口径不含所有历史版本、私有工作区或脚本用户，不能当下载数。[本项目已有问题](https://github.com/3518936226-afk/MoonProbe/issues/3)涉及 CLI 中文路径，不能用来证明流式需求。

## 持续使用的门槛与验证路线

- **本月**　维护者应能用一个公开观察回调重现历史故障。现有证据是一次 39 切点降至 1 切点的实验、四个 MoonBit 开源库的本地消费者和一条未完成前缀差异。没有独立开发者反馈，未测节省工时。先让第二位开发者在干净目录重放，对照人工写测试时需要维护的切点数、首个反例耗时及误报。
- **下一次有价值的迭代**　已完成 MoonStream 预览的本地候选试验和 [JSON Lines 消费者](../integration/jsonl/)。现可请维护者对照人工编写的边界测试，评估自动搜索是否找到额外的回归、接入是否需要使用内部接口。[SSE 集成](../integration/sse/)额外核对事件顺序和重连状态。下一步应确认在实际 SDK 升级时，已有上游测试未覆盖的回归是否值得维护额外规格。
- **一年**　在实际集成需求下研究空块、流内重复结束和取消后的资源回收语义，保留旧语料读取能力。对大于 4 KiB 的输入先评估内存和搜索策略，再调整上限。每次扩展用新真实回归或独立实现对拍验证。
- **三年**　若稳定用于多个项目的发布流程，维护共享回归语料规范和跨版本兼容性套件。可评估私有语料托管和团队发布审计，前提是明确的数据处理需求和客户意愿。没有付费证据前不投入托管服务。

公开贡献优先收录脱敏的最小反例和可重复的外部验证。反馈应记录适配器版本、输入来源、期望、实际签名、独立复现环境和是否允许公开。

## 从审查走向试用

对接入成本最敏感的是已经有自身测试套件的库维护者。为 MoonStream 准备了[无新增依赖的单文件用例](../integration/preview/review/previews_test.mbt)，只用本库的公共接口，配套补丁可以单独审阅。预期的首个反馈是未完成前缀是否包含在等价承诺里，以及逐次可见事件对界面有多大影响。没有把本地运行当成维护者认可。

对 SSE 使用者，另有[两个真实历史回归](../integration/sse-history/)。第一个需要检测跨字节切分，第二个需要检查整段返回值的语义。两者展示同一接入方在不同版本中对两类检查的持续需求。只对发布前原型的指定提交复验，当前发布版和所有旧版的质量无法据此推断。

首次接入可从[独立日志消费者](../REFERENCE-EN.md)开始。在准备上线前，应得到至少一份真实使用者在自己的环境使用库或测试文件的记录，明确版本、耗时、失败输入能否公开以及是否进入长期回归。这里保留尚未获得独立反馈时的判断边界。
