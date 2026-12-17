# 契约生成、缩减与回放的回归记录

2026-12-13 · 基线 [95a6278db6f183f161b6f74abe176eb7f0c18650](https://github.com/3518936226-afk/MoonProbe/tree/95a6278db6f183f161b6f74abe176eb7f0c18650) · Windows x64 · Moon 0.1.20261126 (ccd306a) · moonc 1.0.0-rc1+3c0520448。

以下问题由源码审查和公开 API 测试发现。它们属于原有 JSON 契约引擎。流式分片测试的发现和证据单独统计。

| 可复现输入 | 修复前 | 原因及修复结果 |
|---|---|---|
| 对字符串 "y" 使用带 pattern 的 schema，或对 null 使用未知 type。另用 legacy_validate 检查 3 是否符合 multipleOf 2 | 三项都返回 None，调用方误以为验证成功 | 一次性校验跳过了 schema 检查。现在两个入口都返回 INVALID_SCHEMA 并保留传入的实例路径。这些关键字仍不受支持。需要诊断详情时调用 compile_schema。 |
| integer 仅指定 minimum=1000.5，seed=31，8 个用例 | 生成器抛出 ENGINE_EXPECTATION_MISMATCH | 默认采样上界缩至 1000.5，向下取整得到非法值 1000。现在为缺失的一端保留至少一个整数，覆盖 1001、反向上限和大整数。 |
| 四个可选布尔键 a、a:b、b:c、c，seed=1 | 六对键乘四种状态，只报告 20 个目标 | 冒号拼接使两组键共享标签。含冒号的键改用 JSON 三元组编码，保留其他配对的原标签和 ID。现在 24 个目标均有唯一 ID 与实际覆盖记录。 |
| seed=31，无 maxItems 的外层数组，元素为 60 个双字段对象，或元素为重复 1024 个 U+0001 的字符串 | seeded 生成器分别产出 545 节点、67,637 字节的样本 | 导入时以 minItems+2 估算，采样可能扩至 minItems+3。固定目标已有限制，补充采样缺少复检。现在按实际节点数和规范 JSON 的 UTF-8 大小拒绝超限候选，仍计入 2,000 次访问预算。 |

最后一项约束返回的用例，单个候选在检查前仍需构造。没有承诺进程内存硬上限。跳过超限候选可能使生成结果少于请求数。旧版 generate_legacy 属于历史对照，上述采样修复仅针对 generate 和 generate_result。

## 第一轮复现

[七条回归](../engine/contract_safety_wbtest.mbt) 仅调用公开方法。沿用 whitebox 文件命名便于原生测试驱动收集。可把同一测试文件单独复制到上述基线的 engine 目录，在两份独立工作目录中分别执行下列命令。

~~~sh
moon test engine --target wasm-gc --deny-warn
moon test engine --target wasm --deny-warn
moon test engine --target js --deny-warn
moon fmt --check engine
~~~

| 独立 engine 副本 | Wasm-GC | Wasm | JS |
|---|---:|---:|---:|
| 基线加七条回归 | [30 通过、7 失败](../evidence/december/engine/before.log) | 未跑 | 未跑 |
| 第一轮修复后 | [37/37](../evidence/december/engine/after.log) | [37/37](../evidence/december/engine/fixed-wasm.log) | [37/37](../evidence/december/engine/fixed-js.log) |

旧版 CI 脚本依赖的 12 处源码变异替换点仍各匹配一次，此检查只确认可替换性。两个版本的公开接口文件 SHA-256 均为 800d5070d6d9108944fbbeb48993eb9850532c448f6b09a5d379be0508a61842。直接调用 validate 会重新检查 schema，循环中应先 compile_schema 再复用 validate_ir。回放已改用 load_spec 生成的 input_ir，预检与实际执行共用一份编译结果。

## 旧消费者与开销复核

从仓库根目录运行 [compare-engine.py](../scripts/compare-engine.py)。环境为 Python 3.12.10 标准库、Git、Node 24.20.0 和 [锁定的 MoonBit 工具链](../toolchain.lock.json)，将工具的 bin 目录加入当前进程 PATH。完整运行要求 Git 中存在上述提交。使用不含历史的源码包时，先解压[该提交的源码](https://github.com/3518936226-afk/MoonProbe/archive/95a6278db6f183f161b6f74abe176eb7f0c18650.zip)，运行时加上 --baseline-dir 并指定包含 moon.mod 的解压目录。脚本验证基线与样例的 SHA-256，不自动下载依赖。

~~~sh
python -B scripts/compare-engine.py
python -B scripts/compare-engine.py --summarize evidence/december/engine/first
python -B scripts/compare-engine.py --summarize evidence/december/engine/rerun
~~~

第一条命令把基线和当前工作区的 engine 分别编译到 work 下的独立新目录，使用同一份 [MoonBit 计时代码](../scripts/engine-bench/probe.mbt.in)。可用 --out 指定不存在的目录。其余命令只读取随附的采样数据，检查两个报告摘要、语料数量和累计计数，再重新计算统计值。输出不符时会报错，耗时没有预设及格线。

本地 Node 24.20.0，JS release 构建。使用 [extract-deadline](../examples/extract-deadline.json) 调用 test_report，seed 20261123，32 个用例，内置 buggy 适配器，取返回的 11 条 corpus 调用 replay_report 并选择 fixed。比较两份输出的 sha256(canonical(report))，完整测试报告与回放结果分别匹配以下值。

~~~text
8c2aa77b1b1a637ee02250cc0d1f5003615418f75cec8ec5e028e6402a54676b
f5a297382fa981bde88c0779a9ce734c7a66f4a9ff32d761cf908145bed7f718
~~~

用同一份 spec 在单独 Node 进程内预热生成和回放各 40 次，然后各做 7 轮。每轮计时 100 次 generate_result（种子为轮号乘 100 加序号，均从零计，32 个用例）及 300 次回放。进程顺序为基线、修复、修复、基线。使用 performance.now 计时，统计每版 14 轮的中位数及范围，单位为毫秒。

| 采样 | 每轮工作量 | 修复前中位数（范围） | 修复后中位数（范围） |
|---|---|---:|---:|
| [首测](../evidence/december/engine/first/) | 100 次生成 | 120.76（67.05–149.33） | 102.16（81.25–298.55） |
| 首测 | 300 次回放 | 37.27（25.14–62.70） | 10.35（8.86–27.23） |
| [脚本复测](../evidence/december/engine/rerun/) | 100 次生成 | 71.21（61.98–109.83） | 78.15（65.68–100.00） |
| 脚本复测 | 300 次回放 | 24.66（23.18–37.66） | 8.42（7.48–11.86） |

首测使用独立计时程序，脚本化后在新目录中复测。[复测摘要](../evidence/december/engine/rerun/summary.json) 记录了源码、输入和计时程序摘要。两次测量中，复用编译结果的回放均较快。生成耗时方向相反，复测的中位数增加 6.94 ms。测试时同机有并行任务，无法据此判断生成速度的稳定变化，其他输入和后端也需单独测量。

## 双输入回放的补充基准

新的测量沿用了同一输入、预热和交错顺序。两版都通过上文两条 SHA-256 输出校验。每轮 300 次回放，公开基线中位数为 40.09 毫秒，本次为 20.91 毫秒。每轮 100 次生成中位数为 118.31 和 110.41 毫秒。新增的两份输入检查和递归拷贝在本次计时内。这个结果只代表固定样本和本机运行，期间有其他编译任务。代码不同且机器负载变化，避免与上表的旧测量直接相减。[14 轮原始记录](../evidence/december/engine/current/)

## 从公开基线复查完整覆盖目录

运行 `python -B scripts/compare-engine.py --coverage`。脚本对固定 Git 基线和本地开发树编译同一份公开 API 消费者。无 Git 历史时用上文的 `--baseline-dir`。两次检查在计时结束后开始。预期旧版给出差异清单，编译失败和缺少结果会中止实验。

| 独立检查 | 公开基线 | 本次开发树 | 判断依据 |
|---|---:|---:|---|
| [目标数量](../scripts/verify-goals.py) | [20/35](../evidence/december/round3/before/goals-baseline.json) | [35/35](../evidence/december/round3/goals.json) | 以数组位置数、各层代价和组合数手算目标。包括 6 例必须超限，检查 1,999、2,000、2,001 的边界。 |
| [标量枚举](../scripts/verify-enum.py) | [84/118](../evidence/december/round3/before/enum-baseline.json) | [118/118](../evidence/december/round3/enum-oracle.json) | Python 按可表示浮点数的顺序计数。检查实际用例和目标索引，覆盖次正规数、相邻浮点、单侧边界、Unicode 码点和成员上限。 |

两次输入的摘要见[同源对照](../evidence/december/engine/current/summary.json)。较早的[本地中间版本](../evidence/december/round3/before/goal-intermediate.json)只有 13 例偏差，它已经修复了含冒号的可选键配对。公开基线还漏了四键和八键两例。

### 单个用例预算与目标目录

六层数组对单份样本有限制，但许多小样本可以分别到达不同位置。此前复用了 512 节点限制来截断遍历，1,786 个目标只列出 1,003 个，最深的 648 个全部漏掉。固定长度的相同端点还会在去重前花掉额外预算。现在先按目标 ID 去重，再限制可执行目标数。第 2,001 个不同目标直接返回 `GOAL_BUDGET`。不适用事实单独计数，单份样本仍限制在 512 个节点内。[失败日志](../evidence/december/round3/before/goal-budget.log)与[边界测试](../engine/goal_budget_wbtest.mbt)

### 合法端点与枚举之外的失败样本

字符串长度目标优先沿用可用的占位串，其次寻找具有目标码点数的已验证枚举成员。蓝色和红色的英文单词 `blue`、`red` 现在能同时证明长度 4、3 可达。

如果原有的 128 次采样始终落在枚举内，则尝试有界的确定性查找。字符串用 65 个不同的起始码点，枚举最多有 64 个成员。整数逐一移动，实数按 IEEE 754 相邻可表示数移动。空字符串、布尔和 null 分别处理。若允许的取值全部在枚举内，报告 `enum_exhausts_supported_domain`。此结论仅对支持的数值范围和标量类型成立。三种便携后端逐字节输出相同，114 份可导入契约中 97 份有外部取值，17 份已穷尽，另 4 份非法契约正确被拒绝。[回归测试](../engine/enum_coverage_wbtest.mbt)

### 原始输入必须与缩减输入一同修复

旧版对一次部分修复只试了删除可选字段后的输入，报告 [fixed](../evidence/december/round3/before/replay-process.json)。当前版本先预检整批语料，再运行每条记录的两份输入。若两边都成功才记为 fixed。任一侧改变签名则为 different_failure，其余仍有失败时为 reproduced。输入相同只运行一次。两侧结果不同才附加 `by_input`，主行显示真正触发该签名的输入。相同等级优先显示更小的反例。

[进程实录](../evidence/december/round3/synthetic-replay.json)含 11 个合成场景、21 次独立 Python 调用。语料中第二条不合法时，第一条也不会执行。子进程是真实启动的，错误由夹具注入。请只运行可重复执行、无外部副作用的测试程序。

### 隔离可变输入

加载时保留原始契约的自有副本，编译时复制标量枚举列表。交给回调前递归复制输入中的对象和数组，保留每个标量原来的拼写。此前回调能清空已存语料中的嵌套数组，导致[同一条记录第二次回放无效](../evidence/december/round3/before/persisted.json)。适配器身份不符时，报告入口在执行前拒绝。空错误码现在生成独立的 `ADAPTER_PROTOCOL / EMPTY_ERROR_CODE` 签名，和普通同名业务错误分开。[原始观测](../evidence/december/round3/before/adapter-mutation.json)与[五项回归](../engine/adapter_isolation_wbtest.mbt)

这只隔离交给回调的参数。应用仍需按只读方式使用已编译的 Schema、Spec 及回放记录。主动修改捕获的外部引用、并发写入或在测试回调中执行付费操作均超出该保护范围。
