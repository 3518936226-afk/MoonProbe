# 所有切法都答错时，怎样验证

整段和分片得到相同状态，只能说明这两种读法一致。假设界面等待一个完整的 JSON 对象，接收方无论怎样切分都报告“还没好”。只有知道此处本应完成的独立规则，才能让这个用例失败。

[真实历史回放](../integration/repair-reference/)固定一份 81 字节的上游回归输入，在正文结束、调用 `finalize()` 前读取一次状态。三个版本的最终 JSON 都正确。

| 所用版本 | 128 个分片计划与整段一致 | 参考模型要求稳定时的实际偏移 | 原始及缩减反例回放 |
|---|---|---|---|
| 修复前 | PASS | 0，仍是待定 | FAIL |
| 上游修复提交 | PASS | 81 | PASS |
| 固定的 0.5.0 | PASS | 81 | PASS |

[自动缩减的见证](../evidence/december/round5/semantic-witness.json)保留前 63 字节的两个草稿和一个严格对象。正文从 `{"answer":"'body"}` 缩到 `{"":"'"}`。在这个输入域里，单引号和两个字符串定界仍必需。原来的 80 个切点全部可去掉。这个案例复验了[上游已修复的检查点错误](https://github.com/ZSY2221/moon_json_repair/commit/4e121f8a6c8e22e1ec332841b37c75dec9a6c107)，没有证明分片导致了该故障。

## 选择对照

| 已知信息 | 入口 | 失败记录 |
|---|---|---|
| 只知道同一内容应与切法无关 | `@stream.check`，若关注提前结束另用 `check_prefixes` | 格式 1，原始和缩减计划都必须有切点 |
| 已有独立规格或可用的正确实现 | `@stream.Reference::new` 后调用 `compare` | 格式 2，允许零切点和空字节串 |

`compare` 只检查调用方给出的一种交付方式。没有指定 `cuts` 时使用整段。若先用 `check` 找到了可疑切法，可把该报告的字节和切点传入 `compare`，区分整段与分片究竟哪一方有误。分片一致性搜索仍能在没有可信规格时运行。

## 在 MoonBit 中使用

`expected` 接收完整字节并返回一个 `@stream.Observation`。期望结果只能来自稳定的业务规则或另外一份实现。`observe` 负责运行当前程序。签名及完整用例可读[参考实现](../stream/reference.mbt)和[公开接口测试](../stream/reference_test.mbt)。

~~~moonbit
let spec = @stream.Reference::new("checkout/v1", expected, domain=allowed)
let report = spec.compare(data, observe, cuts=[2], shrink=128)
if report.status == "FAIL" {
  let saved = report.to_json().stringify()
  let result = spec.verify(saved, updated_observe)
  println(result.status)
}
~~~

以上片段放在能传播 `StreamError` 的函数里。输入域 `allowed(bytes)` 决定参考模型对哪些字节有定义。例如，若规格只处理严格 JSON，可启用 `json_mode=true`。两种限制同时提供时要同时满足。未提供限制时，只删切点，不改变字节。若任意字节串包括空串都有定义，可显式使用 `domain=_ => true`。

参考名称要求 1 至 128 个非空白可打印 ASCII 字符。语义变化时更新版本标记。名称用于排除明显的模型错配，无法证明同名实现相同。观察器可用 `spec.start_compare(data).run_async(observe)` 和 `spec.start_verify(saved).run_async(updated_observe)`，也可逐步驱动。期望函数和输入域要保持同步，异步动作由被测程序负责。

- 比较状态码、事件内容和数量、最终值，按此顺序返回第一处差异。缩减要保留同一差异类型、位置、状态码和相关观察项。比如状态码差异不比较原本排在其后的文本。这有助于删去无关内容，也意味着同个签名仍可能有不同原因。
- 初次比较和每个合法候选均在两侧分别观察两次。交付前再确认原例和选定反例。检测到观察漂移时 MoonBit 抛出 `Unstable`。稳定性抽查不能排除全部非确定性。
- 用原来的参考模型主动回放。两个输入均无差异才报告 PASS。仍有相同失败则为 FAIL，失败变为其他签名则为 CHANGED。格式 1 使用 `verify_witness`，格式 2 使用 `spec.verify`。两者均只接受失败记录。
- 验证允许的输入域、原始及缩减的切点和删除可达性。回放只验证当前结果，无法证明历史元数据或优化证书真实。公开前请脱敏并重跑。两份输入均限制为最多 4,096 字节，原始见证文本最多 1 MiB。

## 哪些反例能标注最小

把原始字节和切点按顺序放在一起。例如 `A|B|A` 有五个位置。删除一部分字节或切点能留下 `A|B`，不能留下 `B|B`。要求保留的字节与切点顺序一致，切点不在开头或末尾，也不允许两个相邻切点。选择一份缩减结果后，再对照[独立的可达性检查](../stream/witness.mbt)。

先运行 `spec.exact_budget(data, cuts=[1,2])`，得到确保精确搜索所需的尝试预算，超过 4,096 时返回 `None`。只计算不同的字节和切点组合，先于域过滤。给足预算后按保留字节数、切点数升序检查，首个仍在域内且保留签名的候选即为该排序下的最小尺寸。若都不保持，原输入就是最小解。只有这种精确路径的 FAIL 才标注 `minimal=true`。相同尺寸允许多解，结论依赖参考、被测程序和输入域稳定。详见[计数证明与调用成本](EXACT.md)。

其他情况采用有界的分组删除，额外尝试清空切点或字节。`budgetHit=false` 仅表示当前策略遍历完毕。完整反例 `ABA`、切点 `[1,2]` 上，若出错条件为含 `AB` 且出现分片，先保留第二个切点会停在 `AB|A`。预算 12 时精确路径能直接选中 `A|B`，11 时仍可能错过。在[7,751 个合成用例](../integration/reference-oracle/)中，默认预算 128 使 5,689 个失败获得最小性证明。剩余 23 个失败也命中了独立枚举的最小尺寸，报告仍保留未证明标记。

两种格式都限制序列化的失败见证不超过 1 MiB，包括一个换行。若观察结果较长，请事先将无关内容归一化，保留与业务语义相关的差异。例如对协议事件采用事件名、必要字段和稳定编号，避免把整份日志作为一个值。重放时请对比原始及缩减证据。预查预算不会验证载荷内容、输入域或大小以外的协议语义。

## Node

在 [Node 试用包](../scripts/capsule/README.md)中按示例运行。编程接口与命令行使用同一报告。

~~~js
import {compareAsync, verifyComparisonAsync} from './stream-probe.mjs'
import {reference, observe} from './web-reader.mjs'
import {observe as fixed} from './web-fixed.mjs'

const data = Uint8Array.from([0xe2,0x82,0xac,0xef,0xbb,0xbf])
const r = await compareAsync(data, observe, reference, {cuts:[2]})
if (r.status === 'FAIL') {
  const check = await verifyComparisonAsync(JSON.stringify(r), fixed, reference)
  console.log(check.status)
}
~~~

同步版函数名为 `compare` 和 `verifyComparison`。`reference` 由调用者传入，含 `id`、`expected(bytes)` 和可选的 `domain(bytes)` 与 `jsonMode`。`expected` 和 `observe` 均返回字符串 `code`、`value` 及字符串数组 `events`。不得从见证中加载任何代码。超时与信号约定见[异步指南](ASYNC.md)。
