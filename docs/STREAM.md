# 公开接口与实现取舍

比较不同切分时使用本文的检查器。如果整块处理也可能出错，使用[独立参考与格式 2 的回放](REFERENCE.md)。需要等待异步输入时见[异步接口](ASYNC.md)。

## 把交付语义写进断言

以 [CSV 读取器](../integration/csv-lab/README.md)为例。两种切法可能都报告第二行有错，只有一种交付了完整的第一行。把已交付的行和表头放在 `events`，把错误类别和位置放在 `code`，保留错误之前的事件。切法之间结果一致时仍要用可信的 `expected` 核对预期的第一行。对于需要检验的短读序列，从工具导出 ZIP 即可留下一条指定切点的回归。

## 在测试中直接检查字节分块

`@stream.assert_chunks(data, observe, expected~, exhaustive=true)` 可以直接写在 `test` 内。`observe` 接收 `Array[BytesView]`，每次使用一组新视图。业务拒绝应转换为稳定的 `Observation`，处理器本身的意外错误可以直接抛出。详见[JSON Lines 用例](../integration/downstream/jsonl/partition_test.mbt)。

- `expected` 只核对原始输入的第一次整段观察，事件数组会在调用用户代码前复制。若不同，抛出 `ORACLE`。缩减时不复用固定的业务预期。
- 默认最多尝试 256 次分块。`exhaustive=true` 时自动为 2 至 14 字节输入选择完整预算。显式预算不足或输入超过上限时，在观察前返回错误。整段对照、重试和缩减不计入分块数。
- `FAIL` 表示稳定差异，`UNSTABLE` 表示重复结果不一致。诊断中的 `cuts` 是原始偏移，`reducedCuts` 对应缩减结果。超过 16 个偏移时只显示数目。默认仅缩减切点。若启用字节缩减，需要结合缩减后的字节重放。断言不会显示原文或事件正文，调用者抛出的错误除外。
- 需要完整报告时用 `@stream.start_check(data).run_chunks(observe)`，回放用 `@stream.start_verify(saved).run_chunks(observe)`。对有读取位置和短读语义的源仍可使用 [原始偏移接口](../integration/downstream/csv/main.mbt)。

## 如何选择检查方式

`assert_chunks`、`check`、`start_check` 和前缀搜索均可设置 `mode=@stream.Quick`。默认 `@stream.Strict` 重复每次观察，适合排查不稳定状态。快速模式针对确定性解析器，通过 k 个计划时只需 k+1 次回调。发现差异后会再次观察整段与分块，结果漂移时报告 `UNSTABLE`。若尝试缩减则仍复查最终反例。已通过的切法不复查，可能漏掉间歇性变化。观察器抛出的异常继续交给调用者。

普通 MoonBit 分块、搜索和格式 1 回放上限为 32 KiB，计划预算独立设置。前缀扫描会遍历每个结束位置，参考模型会探索删除候选，二者保留 4 KiB 上限。已有 Node 工具的输入限制保持不变。穷举仍限 2 至 14 字节。首次计划逐字节切分，大样本会分配更多视图。

## 给解析器维护者的约定

在同一段数据上，每种切分都要新建解析器。先按切点依次 feed，最后恰好一次 finish。返回的 `Observation` 有三个字段。参见[公开类型](../stream/pkg.generated.mbti)、[最小示例](../examples/stream/main.mbt)和[实际适配](../integration/moonstream/main.mbt)。

| 字段 | 推荐映射 | 容易犯的错误 |
|---|---|---|
| `code` | 完成、不完整、语法错误、非法预览等稳定类别 | 把所有异常都归到同一类，或把时间戳纳入类别 |
| `value` | 最终文档、错误坐标或稳定的语义摘要 | 比较包含随机 ID 的日志 |
| `events` | 有顺序的完整叶事件，元素可编码为路径与值的 JSON 二元组 | 逐字比较本来就会随切分变化的 StringDelta，或忽略 finish 才提交的事件 |

[MoonStream](../integration/moonstream/main.mbt) 的解析错误可能导致当批事件整体不返回。该适配在错误分支只比错误结果。Vercel 适配把每个前缀能否形成可解析预览映射到错误码，屏蔽随切分变化的预览次数。新适配器要明确自己会漏报什么。

## 从输入到重放

- `chunks(data, cuts)` 接受严格递增的内部字节偏移，切点 k 表示前一段止于第 k 个字节。空切点代表一次整段 feed。可跨 Unicode 字符。分段物化复制只发生在调用这个辅助方法时。
- `check(data, observe, seed~, limit~, shrink~, json_mode~, pairwise~, domain?)` 搜索首个差异并缩减。输入 2 至 32,768 字节，limit 为 1 至 8,192，默认 256。shrink 为 0 至 4,096，默认 128。空输入和单字节没有可测试的切分，拒绝计为通过。默认仅缩减切点。提供纯函数 domain 或开启 json_mode 后才允许删除原始字节。domain 为真表示样本仍在应用定义的范围内。
- `text_chunks(data,cuts)` 把分块字节按 UTF-8 解码为一一对应的文本片段，完整码点在最后一个字节到达时才出现。片段允许为空，开头和中间的 U+FEFF 均保留。遇到非法编码或截断尾部会拒绝整个输入。分析部分 UTF-8 的协议应直接用 `chunks`。
- `check_prefixes(data,observe,seed~,limit~,shrink~,pairwise~,domain?)` 以不同字节位置作为流的结束点。每个位置独立新建实例，包含原文。按业务决定是否筛选结束点。遇到首个失败或不稳定观察就停止。`finding` 保存普通报告，不会带上后续原文字节。
- `verify_witness(raw,observe,domain?)` 用保存的完整报告验证原始和缩小后的两组输入，适合换版本回归。
- `replay(data, cuts, observe)` 独立重放整段和指定切分。相同返回 None，有差异返回 Difference，重复结果变化抛 Unstable。不要只看是否失败，需要比较原签名。报告中的 data/cuts 是缩减结果，original/original_cuts 保留原始输入。

`PASS` 只保证已搜索计划与整段对照相等。错误的整段结果也可能一致，须给整段加独立断言。`FAIL` 有可重放差异。观察到漂移则返回 `UNSTABLE`，不授予稳定签名。控制组及每个搜索计划采样两次，缩减中用单次候选筛选，最后再次双采样。有限次采样无法证明确定性。回调必须同步、可重复且无共享状态，库没有进程超时隔离。

## 调度、比较与缩减

1. [调度器](../stream/schedule.mbt) 在 m=n−1 个位置上用 32 位确定性置换改变访问顺序。先查逐字节，再查单切点、环距离排布的切点对，再按阶枚举其余组合。偶数位置上半圈只取一半起点。最大集合只访问一次。搜索惰性停止，避免保存指数数量的计划。默认种子 20261213。
2. 总计 2^m 种切分，其中包括整段控制。`checked` 只计搜索的非空切点集合，`covered` 是至少出现过的切点位置数，`singles` 是单切点计划数。逐字节一次就可让 covered=m，不能据此断言穷举。仅在 m≤13、实际访问数为 2^m−1 且无不稳定时设置 exhaustive。对更长输入，即使 limit 最大也只是抽样。
3. [比较器](../stream/check.mbt) 依次检查状态码、事件首个分歧、事件长短及最终值。事件差异锁定索引及两边该项，最终值差异锁定两边的值。状态码差异只锁定码对，适配器须给重要原因分配不同码。数组输入和事件输出都复制快照。缺字段的事件项在 JSON 中为 null。
4. [缩减器](../stream/reduce.mbt) 先尝试成组删除切点，失败则细分。JSON 模式先尝试[整项删除](../stream/json.mbt)，识别引号、转义、嵌套及相邻逗号，保留未删字节。同一容器至少有 16 项时，还会尝试去掉首尾之间的各项，以及按成员序号递归二分得到的连续区间。n 个成员至多新增 n−1 个候选，统一按删除字节数从大到小试探。每次接受删除后重新识别结构。[小预算下的退化](BENCHMARK.md)也纳入比较。然后尝试连续字节删除。删除区间 [lo, hi) 后，区间内的切点并到 lo，右侧切点左移 hi−lo，去掉重复和外侧切点。对新字节重新计算整段对照。仅保留签名不变的候选。
5. 对最后接受的同一份输入和切点，重放必须返回与缩减时相同的完整观察结果。原始与缩减字节相同时，不同切点计划的整段对照也必须一致。观测到漂移时返回 UNSTABLE，MoonBit 直接回放会抛出 Unstable。有限次重复仍可能漏掉低频漂移。
6. JSON 模式复用 engine 的有界解析器，拒绝 BOM、非法 UTF-8、重复键和超过 32 层的容器。domain 可以附加业务约束。拒绝的候选也占用访问预算。`budgetHit=true` 时没有跑完缩减，达到局部停止条件也不保证全局最短。输入域、失败签名或种子变化可能改变反例。
6. 空间开销由单个计划、单次观察及原始/当前数据决定。一般 k 个切点只需 O(k) 的计划状态，置换 O(n)，一般组合输出排序 O(k log k)。每次结构扫描产生至多线性数量的区间并排序。总时间受 limit、shrink 和适配器成本支配。报告不限定第三方回调自身的内存和运行时。

## 给搜索分配预算

默认策略优先检查单切点。若怀疑两个位置之间存在相互作用，可传 `pairwise=true`。`pairwise_limit(n)` 按输入字节数返回达到成对覆盖所需的非空计划上限，最大 16。对 m=n−1 个位置，整段和逐字节方案分别提供 00、11。m≤4 时直接使用单切点给出另两种组合。m>4 时，选最小的 k 使 C(k,⌊k/2⌋)≥m，为每个位置分配互异的等重 k 位码。任意两码之间各有一位能区分方向，按位构造 k 行即可提供 01、10。

前缀行不能是常量行或重复行。否则去掉一行后任意两列仍互不包含。取其余 k−1 行的一个均匀随机排列，一列所选的 d 行恰好构成排列开头的概率是 1/C(k−1,d)。各列互不包含，这些事件互斥，概率之和至多为 1，所以列数至多是 k−1 的最大二项式系数，与 k 的选择矛盾。额外计划按原策略继续枚举，跳过已访问的前缀行。实现保留 O(mk) 个切点，k≤15。`pairwiseComplete` 表示已具备成对覆盖保证。早停、三处以上相互作用和指定某处为唯一切点的故障，都可能让成对覆盖达不到预期检出效果。[实测代价](BENCHMARK.md)解释了为什么默认顺序保持不变。

`check_prefixes` 的 `limit` 是所有前缀共用的非空计划总数，控制组、复验和缩减另计。长度从 n 降到 2，先筛选 domain。domain 也约束缩减，必须无副作用。所有长度均不符合时抛 Invalid。预算足够时先均分，小前缀穷举后将剩余份额继续分配。预算不够时等间隔取样，只有一个名额时先看最长前缀。每个前缀按所选调度器从头搜索。`eligible` 是符合条件的长度数，`visited` 是实际进入搜索的长度数。只有全部符合条件的前缀都穷举通过才报告 `exhaustive=true`。筛选期间可能复制 O(n²) 个字节，仍限于 4 KiB 输入。这里模拟每个位置的独立 EOF，不模拟实际网络到达时序。

## 持久化和再验证

原始记录使用格式 1。只接受失败报告，保留规范 Base64 载荷、有序切点及六字段差异签名。JSON 拒绝重复键，整数要求十进制规范拼写，限制为 1 MiB。将字节和切点视为交错的两种符号，贪心匹配缩减序列的最早出现位置。每次取最早位置给后续保留的空间最大，所以无需回溯。额外状态是常数个游标，时间与两组字节和切点总数成正比。该检查能排除无法通过删除产生的记录，不能证明语料来源或签名真实。重放时 domain 来自当前调用者。

原始和缩减两个反例都不再出现差异才是 PASS。任一项出现另一种差异时标记 CHANGED，优先于仍有旧差异的情况。其余存在原签名的情况标记 FAIL。两组计划相同时只重放一次。保存记录中的统计字段仅供说明。JS 对传入对象使用 `replay`，读取文件时应把未预先解析的原文交给 `verifyWitness`，以免重复键在 JSON.parse 时丢失。

## Node 命令行与回放

先执行 `moon build cmd/streambridge --target js --release`。适配器是可信本地 JS 源码。仅将已审阅的模块路径传给命令，反例数据不能指定要执行的模块。以下示例使用故意按块独立解码的错误实现以及流式 TextDecoder 修正版。参数为新的文件名，重复写入会失败。

~~~sh
node scripts/stream-cli.mjs check integration/decoder/per-chunk.mjs integration/decoder/input.json --json --out first.json
node scripts/stream-cli.mjs replay integration/decoder/per-chunk.mjs first.json
node scripts/stream-cli.mjs replay integration/decoder/buffered.mjs first.json
~~~

预期退出码依次为 1、1、0。0 表示已测范围通过，1 表示发现可复现差异，2 表示参数、文件或适配失败，3 表示不稳定或重放签名改变。所有非零结果都应阻断自动发布。check 另支持 `--limit`、`--seed`、`--shrink` 和 `--pairwise`。把 check 换为 prefixes 可以检查提前结束的前缀。该模式拒绝 `--json`，因为截断前缀通常不是完整 JSON。用 domain 自行约束允许的前缀。`--out` 在前缀检查失败时只保存 finding，其他非失败报告不能作为失败反例重放。退出码 3 的 CHANGED 应同时检查 original 与 reduced，reproduced 只代表总体判断仍为 FAIL。默认适配器导出同步 `observe(bytes,cuts)` 与可选的 `domain(bytes)`。添加 `--async` 可等待异步观察，详见[异步接口与超时](ASYNC.md)。详见 [JS 入口](../scripts/stream-probe.mjs)。只重放已知来源的反例。文件上限为 1 MiB。Base64 原文、事件和错误信息可能包含私密内容，提交前另制脱敏且验证过的样例。

## 支持范围

| 能力 | 实际状态 |
|---|---|
| 纯 MoonBit engine 与 stream | Wasm-GC、Wasm、JS 已运行。Windows x64 Native 用 GCC 手工链接同步运行时子集测试。 |
| JS 命令行、外部 TypeScript 历史对拍 | Node 24.20.0。内置 TypeScript 去类型接口会给实验性提示。 |
| MoonStream 集成 | 本地解包消费者在三个便携目标执行，上游源码固定。 |
| 前缀与预览 | 同一 MoonStream 固定提交，三个便携目标。另有 [RepairStream](../integration/repair/) 的 JS、Wasm-GC 独立消费者和[历史版本对拍](../integration/repair-history/)。 |
| 异步宿主 | [分步核心](ASYNC.md)由宿主驱动，测试包含并发搜索、取消、队列背压和 CLI 截止时间。未测真实网络、空 feed、重复 finish 和同一流的并行写入。 |
| 异步消费者 | [JSON Lines](../integration/jsonl/) 运行于 Wasm，[队列](../integration/frames/) 运行于 Wasm 与 JS，Web Streams 运行于 Node 24.20.0。 |
| JSON | 不重写原始数值和转义。未宣称全 RFC、任意精度、全 JSON Schema 兼容。原有约束见[支持表](support-matrix.md)。 |
| 发布状态 | 0.5.0 含 stream 和 engine，增加快速模式。0.3.1 仅含 engine。实际覆盖见[发布验证](../evidence/releases/0.4.0/)。 |
