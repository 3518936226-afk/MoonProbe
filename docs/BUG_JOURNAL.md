# 真实问题与人工对照

## 发布后安装通过，文档入口仍然缺失

0.4.0 的 [Mooncakes 安装](../evidence/releases/0.4.1/registry-0.4.0.json)和教程均通过，在线根页面仍然提示缺少 README。发布文件包含 `README.mooncakes.md` 并指定了非标准文件名。直接检查 `moon doc` 产出的六个 `resource.json`，发现读取到的 `readme_content` 为空。仅执行教程无法发现入口不可见。

0.4.1 向模块、两个库和三个示例提供标准 `README.md`。预检从 ZIP 解包后生成文档，逐页与源码比对，执行教程并引入一次有意的偏移错误。发布后通过[在线检查](../scripts/verify-portal.py)读取页面实际 README 内容，避免把脚本中的字符串误认成用户可见的文档。[本地六页记录](../evidence/releases/0.4.1/guide.json)

## 两份发行包都为空时也必须失败

[首次 Linux 复验](https://github.com/3518936226-afk/MoonProbe/actions/runs/50105167803)在 JSON Lines 打包核对中失败。把同两份源码分别解压到仓库外和仓库内被忽略的 `work/` 里，前者各有 24 个文件，后者各有 0 个。仅比较相等会让两个空包蒙混过关。原来的 24 项计数检查拦住了这次误判。

修复只作用于[提案复测脚本](../scripts/verify-proposals.py)创建的两个临时目录。各自初始化独立的空 Git 仓库后，打包结果不再受上层忽略规则干扰。现在同时核对数量、每个文件的内容和首次独立运行的清单摘要。上游代码无需修改。

## 既有版本的缺陷

[基线加回归](../evidence/december/engine/before.log)为 30/37，[修复后](../evidence/december/engine/after.log)为 37/37。四类问题涉及未支持关键字被接受、单侧整数界限、带冒号的属性名导致覆盖目标碰撞，以及超过 512 节点或 65,536 字节的样本。[触发条件与修复](engine-fixes.md)逐项列明现象、根因和代码位置。

## 开发期间发现的问题

| 触发条件 | 修复前与根因 | 修复及回归 |
|---|---|---|
| 整段、切分回调按奇偶调用次数切换结果 | 交错采样会把两个相同计划当成不同结果。只执行一次成功分片也可能错误标记穷举通过 | 相邻重复对照与分片。发现波动返回 UNSTABLE。[三条失败记录](../evidence/december/stream/red-stability.log) |
| 回调通过闭包改写切点，或改写报告的缩减结果 | 已校验的计划仍是外部数组，且无缩减时原始证据共享数组 | 回调前后快照，各自保留原始切点。[身份与别名回归](../evidence/december/stream/red-identity.log) |
| 双切点产生 corrupt，单切点产生 empty，状态码都为 OK | 仅按 VALUE 类别缩减，替换了原始故障 | 取差异位置的完整值或事件，签名同时比对。CODE 路径仍依赖调用方提供有区分度的状态码。 |
| 删除 JSON 字段时重复空键被 JS JSON.parse 接受 | 初版字节删除无法越过逗号，合法性只检查宿主解析成功。见[原始试验](../evidence/december/stream/early-witness.json) | [结构删除](../stream/json.mbt)按未改写的原始范围处理完整字段和数组元素，调用有界 JSON 解码器拒绝重复键。新增回归用 40 字节样本核对最终字节串及切点。 |
| 空输入或 1 字节没有内部切点 | checked=0 仍为 PASS | check 拒绝不可测试输入。chunks 仍允许单次空 feed。[失败记录](../evidence/december/stream/red-empty.log) |
| 旧变异框架只复制 engine 和 cmd | 新桥依赖 stream，首个变异没编译，未计为检出 | 补齐隔离副本，完整重跑，12 个均进入实际测试。 |
| 可选差异项编码 | 示例首次输出把 Some(value) 编为单元素数组 | JSON 出口显式输出字符串或 null。CLI 检查重放时比较完整签名。 |

## 第二轮审查发现的误报与漏报

| 回归 | 修复前 | 修复和复验 |
|---|---|---|
| 只修复最小反例 | [部分修复](../evidence/december/round2/replay-before.json)已通过，原始逐字节方案仍失败。10 份无效记录只拦下 1 份，其余触发 36 次观察 | 读取原始与缩减两份输入，先验证删除关系，再执行双重重放。部分修复返回 FAIL，签名变化返回 CHANGED。[复验](../evidence/december/round2/replay-regression.json)中 10 份无效记录的调用次数均为零。 |
| 读取事件属性触发第二次删除 | 带 getter 的事件队列在第一次读取时清空，原本存在差异却报告 PASS | 只读取一次并复制事件序列。相同观察器现在报告 FAIL。 |
| JS API 接受拼写错误 | 写成 `json_mode` 时没有实际启用 JSON 模式，错误输入可能通过 | 明确可用字段、同步类型和整数界限。错误配置在调用观察器之前拒绝。 |
| 反例写出后读不回 | 孤立代理项、超大观察值和控制符转义会产生无法回放的记录 | 观察回调必须返回合法 Unicode，按实际转义结果校验文件上限。另做 4,000 次合法 Unicode 往返检查。 |
| 命令行退出码与含义不符 | 抛出 null、错误信息属性再次抛出、异步回调拒绝时，进程可能以 1 退出，容易误判成产品差异 | 同步模式拒绝异步回调并处理其拒绝结果，错误信息缺失时给出固定提示。六种异常均返回 2 且不写反例。[修复前](../evidence/december/round2/boundaries-before.json)与[修复后](../evidence/december/round2/boundaries.json) |

## 第三轮复查

| 问题 | 修复前的证据 | 防回归办法 |
|---|---|---|
| 观察值跨组漂移 | 两份反例字节相同、切点不同。前一组整段观察为 a，后一组变成 b。组内各自产生一致结果，旧版仍报告 PASS。最终缩减也可能只看签名而忽略值的漂移。[失败测试](../evidence/december/round3/before/drift.log) | 相同输入的整段观察跨组比较，最后一次接受的候选重放时检查完整值与事件。两类漂移均视为不稳定。[回归](../stream/drift_test.mbt) |
| 宽 JSON 对象无法有效缩小 | 含 192 个可删除字段的嵌套对象在预算内仍有 1,659 字节。[复现](../evidence/december/round3/before/wide.log) | 优先尝试整个内部区间和连续成员组。该对象缩到 27 字节，两处转义拼写均保留。[回归](../stream/wide_test.mbt) |
| 原引擎目录被截断、合法枚举长度被漏掉 | 同样的覆盖公式在公开基线有 15/35 份不符，枚举消费者有 34/118 份不符 | 分离目标和单个用例的资源限制。在允许范围中检查枚举外的候选。[契约验证记录](engine-fixes.md) |
| 回放误报修复或改变了自己的输入 | 子进程只收到缩减输入，或回调清空数组后无法再回放 | 逐条核对两份输入。回调收到隔离副本。记录不合法时，全批不执行。[回放](../engine/replay_pair_wbtest.mbt)与[可变输入](../engine/adapter_isolation_wbtest.mbt) |

## 本地复现的外部行为

- [MoonStream](../integration/preview/) 对中断在半个转义的相同前缀，归一化事件与预览存在差异。固定版本完整文档对照通过。是否调整不完整前缀的承诺，由上游决定。
- [Node #67561](https://github.com/nodejs/node/issues/67561) 在 24.20.0 能复现。对六个字节 `E2 82 AC EF BB BF`，默认 TextDecoder 在 [1]、[2]、[1,2] 三种切法下丢失 U+FEFF。`ignoreBOM:true` 也会保留真正的文件头，仅作诊断对照。[全部切法](../evidence/december/round2/node-regression.json)

## 已公开、已被上游修复的历史问题

[RepairStream 既有修复](https://github.com/ZSY2221/moon_json_repair/commit/4e121f8a6c8e22e1ec332841b37c75dec9a6c107)覆盖嵌套草稿中引号干扰的问题。[三版回放](../integration/repair-history/)在固定检查点发现旧版未标记已完整的对象，三版终态相同。切点改变客户端何时能观察到这个状态，不能推断切点造成解析错误。

[Vercel AI #15865](https://github.com/vercel/ai/issues/15865) 在 Unicode 转义中途闭合未收齐的字符串，导致无效 JSON 预览。使用 [#16230](https://github.com/vercel/ai/pull/16230) 的父版本和修复版本重放同一 [witness.json](../evidence/december/stream/witness.json)。这条问题由上游报告和修复，本项目验证识别能力。

## 异步回调和超时的两次误判

- **事件数组被提前归还。** 观察器在 Promise 兑现后排队清空事件数组。原包装层先等待、再转换观察结果，错过了分片时多出的一个事件，实际得到 [PASS](../evidence/december/round4/before/borrow.log)。改为在第一个兑现回调中读出并复制事件。无信号和带信号两种用法都能得到 EVENT_COUNT。若调用方在接收前已改写数据，检查器仍无法恢复它。
- **超时后的成功结果。** 7 字节输入恰好调用 128 次观察，回调均通过微任务完成。旧版在让出控制前结束并清除定时器。1 毫秒预算下[三次错误放行](../evidence/december/round4/before/fast.jsonl)，观察阶段跨度均超过 7 毫秒。另有适配器忽略取消后继续持有定时器，或在导入阶段永久等待。现在由主线程检查绝对截止时间，工作线程接收取消并在宽限期后请求终止。[进程回归](../scripts/async-cli-test.mjs)检查退出码、资源清理和报告未被创建。

## 语义检查与缩减

1. 测试构造了无论怎样切分都会漏掉 X 的观察器。用分片检查期望它报告错误时，得到[意外的 PASS](../evidence/december/round5/before/model-red.log)。这是原判据的边界。新增独立的参考检查后，可识别该观察器及[已公开的历史问题](../integration/repair-reference/)。
2. 两个切点分别删除时失败消失，同时删除却能保持原差异。首版[错误保留了两处](../evidence/december/round5/before/ref-gap-red.log)。两个字节组成的 é 也可能只允许直接删除整个字符。参考缩减现在优先尝试清空切点与允许的空输入。
3. 贪心先删一个切点仍可能堵住更短的后续路径。`A|B|A` 保留第二个切点后，局部终点是 `AB|A`，而 `A|B` 同样失败。[先前回归](../evidence/december/round5/before/exact-red.log)推动加入预算受限的[精确路径](REFERENCE.md)。默认预算仍然有非最优解。

## 人工对照

逐块重置解码器、MoonStream 适配器故意漏掉一项叶事件、队列解析器忘记长度以及脚本修改 42 处语义均为主动注入。它们用于验证测试能失败，不能计为发现了 42 个产品缺陷。[AI 复核过程](AI_WORKFLOW.md)与[正式验证](VERIFICATION.md)分列。

## 两个独立参考结果覆盖了同一个局部变量

第五轮总验证已经完成流式模块的全部测试，生成汇总时却报 `KeyError: 'api'`。在检查格式 2 的接口统计后，脚本又把 Vercel 的独立参考结果写进同一变量。修复后两个结果分别保留，统一验证从新目录重跑。[证据检查](../scripts/check-evidence.py)还将汇总里的接口和命令数与实际用例、独立参考和试用包的输出核对。仅有单项通过日志不足以判定整轮完成。

## 格式 2 的生成器可以返回不能重放的失败

独立接入测试把实际返回值分别设为 1,048,576 个 ASCII 字符、180,000 个空字符及 350,000 个汉字。主实现者用两个输入字节复验。JSON 序列化后各为 1,048,838、1,080,262 和 1,050,262 字节。原来的比较接口均返回 FAIL，[直接重放却因超出 1 MiB 被拒绝](../evidence/december/round6/before/refsize-red.log)。命令行已有单独的输出校验，库接口缺失这道检查。

两种失败格式现在共用 `validate_failure_size`，考虑转义扩张、UTF-8 字节数及一个末尾换行。大型结果才需要构造完整 JSON 再确认。修复后恰好 1 MiB 的文件仍能重放，超过一字节会在生成报告前报错。三个扩张例在同步和异步模式下都被拦截。见[公开 API 回归](../scripts/reference-test.mjs)。

## 安装被打断后无法原地重试

先解压编译器到最终位置，再读取 core 的旧流程会在中途留下 `bin/moon.exe`。若此时归档缺失，下次启动会先拒绝已有工具链。另一个问题是半份下载会占据缓存终名。这两条由代码审查发现，未用用户的安装制造故障。新的[离线模拟](../scripts/test-install-toolchain.ps1)覆盖中断、错误校验、编译器版本不符和 bundle 失败。新归档与整个安装分别先校验后启用。先前已经存在的目录保持原样。
