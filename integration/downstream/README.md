# Reproduce the downstream tests

These adapters use pinned sources. The [mooncsv maintainer](https://github.com/moonbitstack/mooncsv/pull/1#issuecomment-7981616123) applied the fix and tests in 0.2.1. [moonvar](https://github.com/moonbitstack/moonvar/pull/1) merged the short-read regression. Both use native tests. The [JSON Lines proposal](https://github.com/bingchen10086/jsonl-inspector/pull/1) is open.

RC3 warns about all-private fields in public structs. The replay harness exempts just `pub_struct_all_private` in the temporary package manifests for the pinned moonvar slice, mooncsv, scanner and scanner/schema packages. The pinned MoonBit implementation files and the assertions stay unchanged. MoonProbe and its adapters keep `--deny-warn`.

| Goal | Start here | What the test checks |
| --- | --- | --- |
| Test a push parser | [JSON Lines test](jsonl/partition_test.mbt) | Feed borrowed byte views to a fresh scanner. Verify exact record bytes, offsets, line order, limit recovery and EOF against an explicit oracle. |
| Exercise a pull reader | [CSV driver](csv/main.mbt) | Simulate legal short reads with a real `ByteSource`. Include all records delivered before a parser error in the observation. |
| Separate multiple cuts from single splits | [Control](single/control_test.mbt) | Check the whole fixture and every individual boundary with ordinary MoonBit assertions. |

## 从一次丢行到原生回归

在本轮的**源码根目录**运行。需要 Python 3.11+、Git、Node 24、MoonBit 1.0.0 RC3。首次联网获取下表两个读取器和 moonvar、moonknob 的[固定提交与树](../../evidence/delivery/delivery.json)，会编译其中的代码。只在新建的临时副本内测试。重跑请换一个空输出路径。

~~~sh
python -B scripts/verify-downstream.py --delivery --out work/row-check
~~~

2026-12-23 在 Windows x64 上用 Python 3.12.10、Node 24.20.0、moon 0.1.20261207、moonc v1.0.0-rc2+ca74ebe6d 本地运行。使用已缓存的 Git 对象，新建工作区、打包、编译及双版本验收共 30.26 秒，退出码 0。首次下载另计。

### 检查分段字节源的读取契约

同一条 `--delivery` 命令分别在原版和候选版的工作区运行 [两项测试](csv/reader_wbtest.mbt)，日志在 `csv/reader.log` 和 `candidate/reader.log`。第一项检查 moonvar 0.3.4 的连续字节源及 `PartialRead` 限读。第二项把带空段的 `SegmentedSource` 交给真实 mooncsv。每次请求 4 字节，先核对表头、带引号的跨段字段 `a,b`、无末尾换行的第二行和 EOF，再用 [test_reader](../../stream/README.md#test-a-positional-reader) 检查同一个字节源。两层分别使用手写的记录和字节预期。

**负向对照**　在独立副本把 [moonvar 的段内起点](https://github.com/moonbitstack/moonvar/blob/3c225648557c5281ad2982bf7d2a3c21bab86b19/src/slice/source.mbt) 改成所在段的开头。CSV 恰好按段边界读，仍能得到全部预期记录。变长读取第二次从 `id,n` 的偏移 1 开始，期望 `d`，实际重复了 `i`。只有该项出现以下诊断才算检出，详见 `segment-offset/mutant.log`。

~~~text
MoonProbe read_at offset=1 capacity=2 byte=1 expected=100 actual=105
~~~

这是主动注入的偏移错误。固定的上游版本均通过。简单的段内偏移断言同样可以发现这个问题，公共入口的价值在于为不同实现重复执行同一组检查。这里验证的是字节源，CSV 记录的业务预期仍由调用方提供。

### 让短读和 I/O 错误可复现

同一条 `--delivery` 命令还在原版和候选版的工作区分别运行 [5 项短读与故障测试](csv/partial_read_wbtest.mbt)，日志为 `csv/partial-read.log` 和 `candidate/partial-read.log`。这 5 项使用 MoonProbe 源码包，和下方 9 项无需 MoonProbe 的原生回归分开统计。

1. `moonvar` 连续短读仍能读满目标窗口。请求超出真实剩余字节时，检查截断位置和可用长度。
2. `mooncsv` 读取 `a\nb\n`。第一次限读两字节，先收到 a。第二次模拟字节源抛出 `Truncated`，核对读取器报告的错误。显式再次调用应收到 b，最后才到 EOF。
3. 把 `a\nb\n` 的 8 种切法逐一转换成限读步骤，在完整前缀后追加故障。每次核对两条记录、错误和脚本剩余步数。底层使用能按要求填满缓冲区的内存源，因此故障始终出现在偏移 4。任意真实设备若提前短读，需按实际返回字节重新判断位置。
4. `moonvar` 在偏移 1 读取 5 字节，正常分三次返回 2、1、2 字节。逐次打断这三次读取，核对错误标记。显式重读整个范围，单次故障后必须恢复 `bcdef`，持续故障下仍须报告同一错误。
5. `mooncsv` 对 `a\nb\n` 用 `cut_plans` 的 7 种切分加整块读取。每种都测到 EOF 探测为止。按故障前实际分块的完整行核对已交付内容。单次故障后重试应完整得到 a、b 各一次。持续故障再读一次仍应报错，且不能新增记录。

第 4、5 项使用 [SQLite 的逐次 I/O 故障测试方法](https://www.sqlite.org/testing.html#i_o_error_testing)。每种分块先正常运行一次，再按调用序号依次注入单次和持续故障。CSV 的 8 种分块共 20 次数据读取和 8 次 EOF 探测，因此每个版本有 28 个位置、56 次故障运行和 8 次正常运行。位置按各自的正常路径统计，不代表独立缺陷数。

**负向对照**　`--delivery` 在两个固定版本通过后，另建一次性原版副本，让 `SourceReader::refill` 将连续第二次读取错误误报为 EOF。只有 CSV 遍历一项应失败，且必须报 `MoonProbe read=1 mode=persistent contract failed`，其余 4 项必须通过。用整块读取和 `fault=(Persistent(1), error)` 可定位到同一情况。查看 `repeated-error/mutant.log` 或 [CI 变异检查说明](../../docs/VERIFICATION.md#读取故障与单字节边界的变异检查)。此处模拟的是人为错误，固定源码和依赖缓存保持原样。

这是两个固定版本在模拟 I/O 错误下的行为检查，不能据此推断上游承诺所有 I/O 错误都可以重试。切换读取器时只替换字节源适配与断言。[操作语义与最小示例](../../stream/README.md#script-short-reads-and-io-failures)

### 自动找出相差一字节的两次读取

[OurAirports](https://ourairports.com/data/) 两条连续记录共 206 字节。第一行 `00AK` 含换行占 98 字节。第二行的坐标内容从零基偏移 167 开始。设置 `max_field_bytes=32` 后，第 200 个输入字节触发同一错误 `Exceeded(field_bytes,32,33)`。限长是人为设置的策略，源文件没有插入错误。这里的通过要求**先交付第一行的全部 13 个字段，再报指定的错**。

| 首读 + 剩余字节 | 原版先交付 | 候选版先交付 | 为什么要检查这一侧 |
| --- | --- | --- | --- |
| 97 + 109 | 空 | 00AK | 第二批同时包含第一行的换行和第二行的错误 |
| 98 + 108 | 00AK | 00AK | 第一批恰好结束一行 |
| 199 + 7 | 00AK | 00AK | 第一批读到坐标的第 32 字节 |
| 200 + 6 | 空 | 00AK | 第一批同时包含完整行和错误，余下字节无需再读 |
| 206（整读） | 空 | 00AK | 原有整读对照 |

[原有缩减](../../evidence/delivery/airport-witness.json)经 8 次尝试将 205 个切点缩至 `[199]`，与整读相差 7 字节。[手写测试](native/airport_test.mbt)另选了 200。现在[驱动](delivery.mbt.in)用首行实际长度作中间点，在 `1..98` 和 `98..206` 内分别查找。[实测](../../evidence/delivery/boundary.json)前者调用读取器 18 次，后者 16 次，含重复采样。两端都漏行的 `1..206` 本身无法表明中间存在成功读取。

[`locate_boundary`](../../stream/boundary.mbt)固定输入，每次只改变首次读取长度，余下字节作为完整一块。一个端点须满足显式预期，另一个端点须偏离它。二分时保留相反结果，不假设通过区间连续。每个位置读取两次，出现漂移、第三种结果或没有一过一挂时，驱动停止导出。通用接口只保证局部相邻，不保证首个、唯一或全局最小。对照实验还发现，原版用固定块长 97（97 + 97 + 12）会交付该行，不能用它替代 97 + 109。

### 自动生成下游原生测试

[验证器](../../scripts/verify-downstream.py)将原版发现的切点与 Python 标准库独立解析的字段写进 [`boundary_test.mbt`](../../evidence/delivery/boundary_test.mbt)。文件含原始字节、精确的短读方式、行号、逐字段字节和具体错误。两个版本使用同一文件。CI 将重新生成的文件与此样本按字节比较。仅保留回归时，把文件放进已有依赖的 mooncsv 模块 `src/` 后运行

~~~sh
moon test src/boundary_test.mbt --target js --deny-warn
~~~

新文件单独包含 4 个测试。原版应只在 97 和 200 失败，候选全部通过。无需安装 MoonProbe 或 Python。生成器只针对这个 CSV 限长契约，其他读取器可复用[定位接口](../../stream/README.md)，自行提供观察函数、业务预期和原生断言。

**替换输入。** 保存以下两行为 `demo.csv`，编码 UTF-8，无 BOM，换行 LF。不要提交私有数据，生成文件和报告可以还原输入。

~~~csv
雪,"a""b",\{x}
abc,def,123456
~~~

~~~sh
python -B scripts/verify-downstream.py --delivery --boundary-csv demo.csv --field-limit 5 --out work/custom-check
~~~

这两个选项只替换导出用例，既有回归仍使用固定数据。要求无表头、两条非空单行记录、首行未超限、第二行字段超限，总计不超过 32 KiB。带末尾 LF 的示例共 31 字节，本地独立验证得到 15 失败、16 通过、29 通过、30 失败。生成文件在候选版 4 项全过。以上是自建复现实验。

### 相同的 32 次调用能看出什么

[输入快照](airport-256.csv)直接取自 [datasets/airport-codes 固定提交](https://github.com/datasets/airport-codes/blob/6949c79e74e542492d001477701ccedc8164579b/data/airport-codes.csv) 的前 256 条数据记录，去掉表头后字节不变。每 8 条构成一个独立输入，共 32 组。每条恰占一行。可用 `b"".join(raw.splitlines(keepends=True)[1:257])` 从原文件字节重建。原文件 SHA-256 为 `8d42ab1c75efa165411452c7e97c33af5d8f315b43db83929dff768e477d2d8b`，快照哈希见[结果](../../evidence/delivery/airports.json)。[来源说明](../../THIRD_PARTY_NOTICES.md)。

Python 标准库 `csv.reader(strict=True)` 独立解析并按 UTF-8 **字节**计长。将首个超限字段之前的完整行作为本次交付预期，对照行号、每个字段的原始内容与终态。这个预期是评测选用的策略。实际结果来自两个固定版本的 MoonBit 读取器。16 字节策略下 32 组均首行超限，默认 16 MiB 下全部正常结束，两组对照均无遗漏。下表使用 32 字节策略。

| 每个输入的读取方式 | 每版调用 | 原版有遗漏的调用 | 与整读不同的输入 | 首次观察分歧的调用 | 候选遗漏 |
| --- | ---: | ---: | ---: | --- | ---: |
| 均匀单切点 | 1,024 | 506 | 18/32 | 17 组第 5 次，1 组第 6 次 | 0 |
| 固定块长 | 1,024 | 139 | 18/32 | 第 2 次 | 0 |
| 成对覆盖优先 | 1,024 | 304 | 18/32 | 第 2 次 | 0 |

- 第 1 次均整读，缓冲区取实际输入长度。其余 31 次单切偏移为 `floor(i × 长度 / 32)`，i 从 1 到 31。固定块长依次为 1、8、16、…、240 字节。成对覆盖使用 `cut_plans`，种子 20261213，先逐字节再生成覆盖计划。不同策略可能在同一输入上用到相同切法。
- 三种策略在原版都发现相同的 18 组。只看终态全都漏检。整读配独立预期第一次就能发现遗漏。固定块和成对覆盖同样早发现分歧，二者的第 2 次都是逐字节读。没有证据把这个结果归功于后续成对覆盖。各调用处理的字节和短读次数不同，时间不能用于速度排名。调用计数不能折算成独立缺陷数或线上概率。
- [驱动](delivery.mbt.in)在调用前确定切点，结果不会改变后续预算。`@stream.cut_plans(n, limit=31, pairwise=true)` 返回与 `check` 一致的非空切点迭代器，整读由调用者安排。无需隐藏事件或在第一个差异处退出。需要缩减时另用 `check` 与 `verify_witness`。[验证器](../../scripts/verify-downstream.py)会在终态不符、候选遗漏、原版不再复现、预算变化或原生诊断不符时失败。查看 `work/row-check/airports.json` 的 `firstDifference` 可核对每个分歧组和首次调用序号，均从 1 开始。

### 同一个错误，前一行去了哪里

下列输入是刻意构造的短样本，读取器来自真实项目。关闭表头，输入 `a\nb"x,ignored\n` 共 14 字节。整读与逐字节读都报告第 2 行第 2 列出现裸引号，只有后者先交付了第 1 行的 `a`。[实际反例](../../evidence/delivery/witness.json) 中 `EVENT_COUNT` 的 `event=0` 表示第一个交付事件已经不同。它不是语法错误的字节偏移，外部观察也无法定位内部状态在哪条指令被丢掉。

| 固定版本 | 整读 `61 0a 62 22` | `61 0a 62` 接 `22`，切点 3 | 最终状态 | 回放原始和缩小输入 |
| --- | --- | --- | --- | --- |
| 本次要求 | 行 a | 行 a | BareQuote(2,2) | 两次都先交行 |
| [mooncsv 0.1.0 原版](https://github.com/moonbitstack/mooncsv/tree/6035bc2da7fdb609e077669590309bc6e6918faf) | 空 | 行 a | BareQuote(2,2) | FAIL |
| [交付修复候选](https://github.com/3518936226-afk/mooncsv/tree/2cafd090b13d346ef9a7210f345a1f3898278970) | 行 a | 行 a | BareQuote(2,2) | PASS |

MoonBit 用递增字节偏移表示短读。`[3]` 在本例中意味着先读 3 字节，再读 1 字节。默认严格检查先对照整读，复查差异后再缩减。保留同一个事件索引、两侧错误以及缺少的事件，最终将输入缩到 4 字节、13 个切点缩到 1 个。报告里的 `expectedItem=null` 只指整读侧没有事件，独立业务期望来自下文。候选使用原版保存的同一报告再验证两组计划。搜索预算和输入域有限，不能据此声称全局最短或候选完整正确。

实际输出节选，耗时另列。用上面同一条命令即可重新生成 `witness.json` 和 `delivery.json`。

~~~text
quote: 14 bytes cuts=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13] -> 4 bytes 61 0a 62 22 cuts=[3] EVENT_COUNT event=0
csv expected=['a'] whole=[] cut[3]=['a'] terminal=BareQuote(line=2, col=2)
csv native exit=2 passed=4/9 replay=FAIL
candidate expected=['a'] whole=['a'] cut[3]=['a'] terminal=BareQuote(line=2, col=2)
candidate native exit=0 passed=9/9 replay=PASS
~~~

### 为什么期待先交付

1. [上游公开接口](https://github.com/moonbitstack/mooncsv/blob/6035bc2da7fdb609e077669590309bc6e6918faf/src/stream.mbt#L154-L166) 区分已完成的行和表头。[原生测试](https://github.com/moonbitstack/mooncsv/blob/6035bc2da7fdb609e077669590309bc6e6918faf/src/csv_test.mbt#L124-L141) 检查分段读取时先得到表头、再按顺序取得记录。原版同一行在不含后续错误的读取中确实可见。
2. [原版 refill](https://github.com/moonbitstack/mooncsv/blob/6035bc2da7fdb609e077669590309bc6e6918faf/src/source_reader.mbt#L41-L85) 等整批 push 返回才把记录放进队列。后续错误可能提前结束这次调用。[候选测试](https://github.com/3518936226-afk/mooncsv/blob/2cafd090b13d346ef9a7210f345a1f3898278970/src/csv_test.mbt#L176-L220) 把错误前已完成的记录和表头应先交付写成明确断言。
3. 原版测试没有完整规定出错时的交付顺序。[维护者已将先交付完整记录的修复纳入 0.2.1](https://github.com/moonbitstack/mooncsv/pull/1#issuecomment-7981616123)。不把它推广到要求全有或全无的批量导入。手写期望表和原生测试判断是否满足该契约，独立读取器仅核对实际观察。

### 把测试留在下游

将 [delivery_test.mbt](native/delivery_test.mbt) 复制到对应 mooncsv 工作副本的 `src/`，依赖就绪后在模块根目录执行 `moon test src/delivery_test.mbt --target js --deny-warn`。文件仅用上游已有的导入。若要换首行，将测试中的 `check_delivery(b"a\nb\"", 4, false, "a")` 改为 `check_delivery(b"q\nb\"", 4, false, "q")`。修改示例不计入本次实测。

[验证器](../../scripts/verify-downstream.py) 在两个不含 MoonProbe 的隔离工作区中各运行 4 项语法与正常输入检查、1 项手写机场回归和默认生成的 4 项边界回归。正常的两行到 EOF 和短读切点 3 两版均通过。原版应报告缺 a、缺表头 h、199 与 200 字节交付不一致，另有自动生成的 97 和 200 两项缺行。检查结构化失败记录与测试汇总，拒绝其他失败。编译失败、超时、错位错误、原版未复现或候选回退都会阻断。此前在四项测试中把候选副本的 `src/source_reader.mbt` 暂时换回原版后，原生测试重新出现同样两条失败，验证器拒绝通过。[对照记录](../../evidence/delivery/controls.json)

## 五个样本的公平比较

按次序固定为正常两行、14 字节错误输入、4 字节反例、4 字节表头 `h\nx"` 和开头便出错的 `x"`。每版用相同的五个输入、方言和手写预期。前两种策略分别只整读一次和遍历每个单独切点。第三种用 cut_plans 固定种子 20261213、优先成对覆盖，整读加至多 7 个非空计划。同一批实际读取按终态和完整事件分别评分。严格缩减与回放单列。

| 同一份 4 字节丢行样本 | 只看最终状态 | 核对已交付记录 |
| --- | --- | --- |
| 普通整读 | 未检出，原版和候选均为 BareQuote(2,2) | 原版 1/1 次丢行，候选 0/1 |
| 多切点含整读 | 未检出，两版全部 8 次终态相同 | 原版 2/8 次丢行，候选 0/8 |

上表入口是本页命令和 `work/row-check/{csv,candidate}/delivery.log` 的第 3 个样本。下表为 2026-12-18 的基线数据。当前命令可复核相同计数，生成计划的时间不再计入。参见[结果 JSON](../../evidence/delivery/delivery.json)。读取次数包括实际对照，耗时为 JS release 下五个样本耗时之和，单位毫秒，含驱动与分组，排除编译和单列的搜索。两个断言共用观察，不将其计为两次读取。

| 读取器与策略 | 样本 / 读取 | 终态异常 | 未交付次数 | 命中样本号 | 特征数 / 首个样本 | 毫秒 |
| --- | ---: | ---: | ---: | --- | --- | ---: |
| 原版整读 | 5 / 5 | 0 | 3 | 2、3、4 | 2 / 2 | 0.1675 |
| 原版单切点 | 5 / 23 | 0 | 15 | 2、3、4 | 2 / 2 | 0.2469 |
| 原版多切点 | 5 / 34 | 0 | 13 | 2、3、4 | 2 / 2 | 0.8059 |
| 候选整读 | 5 / 5 | 0 | 0 | 无 | 0 / — | 0.5305 |
| 候选单切点 | 5 / 23 | 0 | 0 | 无 | 0 / — | 0.3477 |
| 候选多切点 | 5 / 34 | 0 | 0 | 无 | 0 / — | 0.8846 |

- **同一断言下打平。** 三种策略都发现第 2、3、4 个样本。记录缺失与表头缺失按事件类型和终态分成两种特征。第 2、3 个样本来自同一反例，不算两项独立缺陷。仅看多切点的一致性会命中第 2、3 个，漏掉第 4 个。所有切法都漏 h 时需独立预期。预算不同，时间不支持效率排名。
- **单切点与固定块长不同。** 初判认为切点 1 和每次读 1 字节一样。[独立驱动](../csv-lab/independent.mbt.in) 在原版各查 8 种计划，行样本只有掩码 0、1 丢行，表头样本 0 至 7 全部缺失。掩码 1 是 1+3，掩码 7 是 1+1+1+1。后者已在出错前独立交付 a。无需展开十例的大实验。
- **缩减的实际价值。** 整读、单切点与上表的受控计数均未做缩减。另对第 2 个输入严格搜索，原版首个计划即命中，23 次缩减尝试，37 次读取，13 → 1 个切点，4.9753 ms。候选 7 个非空计划、16 次读取、3.5448 ms，未检出差异，无缩减。回放耗时未单独计量。旧版[十例枚举](../../evidence/releases/0.4.1/census.json)每版 13,530 次，原版 2,076 次遗漏、候选 0 次，其中 2,048 次来自一个样本。这些是读取计划数，不代表生产故障率。

## 换读取器要改什么

| 共同阶段 | [CSV](delivery.mbt.in) | [JSON Lines](jsonl/partition_test.mbt) |
| --- | --- | --- |
| 提供读取适配 | 按偏移限制 ByteSource 的短读，用记录、表头和错误位置生成观察值 | 用新的 Scanner 逐块 feed，并在结束时取最后一行，记录行号、偏移和拒绝原因 |
| 写业务预期 | 指定已完成的第一行或表头以及下一条错误 | 指定接受两行、拒绝一行、保留末行，并核对行号与字节偏移 |
| 生成、缩减、回放 | `check`、`verify_witness` 直接接收字节和切点 | `assert_chunks` 用借用视图断言，需要报告时使用下方接口 |

两者进入同一套 `start_check` 和 `start_verify`。将 JSON Lines 例子里的 `parts => { ... }` 提取为 `observe`，保留业务期望断言，便可取得可回放的报告。以下片段仅用于已经发现差异的情况。

~~~moonbit
let report = @stream.start_check(input, limit=8).run_chunks(observe)
let saved = report.to_json().stringify()
let replay = @stream.start_verify(saved).run_chunks(observe)
~~~

本轮在独立目录用两份扫描器验证了这一片段。只在受控模拟中改变 CR 计长，得到 `[4,5]`。同一报告在模拟版回放 FAIL、在原版 PASS。原生扫描器没有发现该缺陷。无需改引擎，也没有引入新 Schema 关键字。这里的独立运行是作者侧复现，不能计作第三方采用。

**排错**　找不到 `--delivery` 时确认处于本轮源码根目录。已发布的库不带仓库脚本。缺固定依赖时检查 GitHub 连通性或使用配套离线缓存，原生测试失败时先看 `native-csv/native.log` 与 `native-candidate/native.log`。输出目录须为新路径。

## One command from the MoonProbe root

Use Git, Python 3.11+ and the MoonBit 1.0.0 RC3 toolchain. The script uses the selected `moon` on PATH. The default target is JS. Use a new output directory each time.

~~~sh
python -B scripts/verify-downstream.py --out work/downstream-first --target js wasm-gc wasm
~~~

The [script](../../scripts/verify-downstream.py) builds the current package, fetches five exact Git commits, checks tree IDs, copies only the necessary packages to isolated workspaces and calls `moon` with frozen resolution. It runs MoonBit code from the pinned projects. Review those sources before running. No global dependency installation or mutation of an upstream checkout is required. Linux CI includes native. The Windows MinGW runner uses a separate native harness for MoonProbe.

For an offline rerun, retain `work/downstream-cache` and the package from the first run.

~~~sh
python -B scripts/verify-downstream.py --offline --archive work/downstream-first/package/publish/3518936226-afk-moonprobe-0.6.0.zip --out work/downstream-again
~~~

The archive must match the current source. Inspect `summary.json` and the logs in the output directory. In this benchmark the old CSV implementation must reproduce the known differences. A compiler error, changed failure type or timeout cannot count as a successful negative control.

## 为什么同时检查分块和业务预期

[mooncsv 0.1.0](https://github.com/moonbitstack/mooncsv/tree/6035bc2da7fdb609e077669590309bc6e6918faf) 的拉取式读取器在一次读取内先遇到完整行、再遇到不合法引号时，可能丢失已完成的行。用十六进制 `61 0a 62 22` 并关闭表头。块长 1、2、3 时先读到 `a`，再得到第二行第二列错误。块长 4 时首次读取就报错。MoonProbe 从 14 字节的合成输入缩减到这四个字节和切点 `[3]`。

还要检查 `68 0a 78 22`。启用表头时，原版所有切法都漏掉了本应先返回的 `h`。这条输入的切分检查通过，独立预期失败。验证器用手写表格核对行号、各字段原始字节和错误位置，不用同一解析器生成预期。

| 每个后端 | [上游原版](https://github.com/moonbitstack/mooncsv/commit/6035bc2da7fdb609e077669590309bc6e6918faf) | [修复候选](https://github.com/moonbitstack/mooncsv/pull/1) |
| --- | ---: | ---: |
| 输入数 | 10 | 10 |
| 出现分块差异的输入 | 5 | 0 |
| 至少一种块长不符合独立预期的输入 | 6 | 0 |
| 实际检查的非空切分 | 5,138 | 13,520 |
| 逐一核对的固定块长 | 72 | 72 |

遇到第一个稳定差异时停止搜索，因此两列实际切分数不同。多条输入可以触发同一种原因。这些数值不能相加作为独立缺陷数。候选补丁不改变外部依赖或公开签名。对于已报告的语法错误，后续拉取结束，是否采用这项行为由上游决定。

## JSON Lines 的对照实验

[jsonl-inspector](https://github.com/bingchen10086/jsonl-inspector/tree/fd9724e07c16b0fdcbe85db0fbb6acff899aad26) 已有 15 项模块测试。新的独立测试在 13 字节内同时包含双字节字符、恰好达到长度上限的记录、CRLF、超长行和没有换行符的末行。每次从头创建扫描器，核对事件及有效和无效行数。原版通过全部 4,095 种非空切分。

负对照仅在临时副本里改变一条条件，让单独成块的 CR 错误地占用行长额度。原有测试、整段和所有 12 个单切点都通过。组合检查检出首条事件有误，切点缩为 `[4,5]`，刚好把 CR 隔开。**这是模拟回归，未在该项目原版发现此错误。**

## Run the proposed changes as submitted

This historical check pins the first CSV and JSONL proposals, including the JSONL test against MoonProbe 0.4.0. The current PR heads have changed. To exercise those exact revisions separately from the current package, use Node 24, the RC2 SDK, Git and Python 3.11+ with network access.

~~~sh
moon update
python -B scripts/verify-proposals.py --out work/proposals-first --target js wasm-gc wasm
~~~

The [record](../../evidence/releases/0.4.1/proposals.json) contains both tree IDs and commit IDs. The runner expects the original CSV source to fail two new tests before applying the proposed change. It checks all original JSON Lines files, all 24 packaged files and the contents of the test-only registry dependency. These checks document the earlier proposals. See the top of this page for adoption status.

To export a test for a single read plan, use [the offline CSV lab](../csv-lab/README.md).

## In your own repository

Start with the [test-only import](jsonl/moon.pkg) and replace the scanner callback. If the production module must remain free of additional dependencies, keep the check in its own nested module. For a test under `tests/partitions/` with the library at the repository root, put `members = [".", "../.."]` in the test directory's `moon.work`. Declare both the root module and MoonProbe in that directory's `moon.mod`. A local `.moonignore` containing `*` excludes the check from the parent package. Ignore `/_build/` and `/.mooncakes/` in the local `.gitignore`. Verify the published file set with `moon package --list` before distributing.

For a stable regression include the fixture, decoder revision, target and expectation. Avoid submitting confidential inputs. The compact assertion omits data and observer text. A full report or an exception raised by your adapter can contain them.
