# 接入异步解析器

假设接收方刚读完一条消息的长度，正文要等下一块才到。把接收方换成每块新建的解析器，可能把正文误认作另一条长度。这个错误经过一次整段测试看不出来。[容量为 1 的队列示例](../integration/frames/)把五个字节的输入缩到只需在第四字节后暂停就能复现。以下例子都在本地开发源码中运行。

## 先选择需要的检查

| 想验证的问题 | MoonBit 返回步骤的入口 | JS 返回 Promise 的入口 |
|---|---|---|
| 整段成功，分片会变吗 | `start_check(data)` | `checkAsync(bytes, observe, options)` |
| 提前结束会改变预览吗 | `start_prefixes(data)` | `checkPrefixesAsync(bytes, observe, options)` |
| 已知一组切点，需要单次对照 | `start_replay(data, cuts)` | `replayCutsAsync(bytes, cuts, observe, {signal})` |
| 修复能否同时解决原始及缩小反例 | `start_verify(raw)` | `verifyWitnessAsync(raw, observe, {domain, signal})` |

单组切点只比较当前输入，没有旧记录可供核验。验证修复时请把未改写的失败记录交给最后一行的入口。重放前解码再编码 JSON 可能抹掉重复键。

## 从现有 MoonBit 应用调用

在导入 `3518936226-afk/moonprobe/stream` 的异步函数里，先让接收方处理一次完整输入，再接入搜索。回调中的每次观察必须独立，解析器及队列应当在回调内部建立和关闭。下面给出调用关系，完整的读取、关闭和异常分支见[运行样例](../integration/frames/main.mbt)。

~~~moonbit
let search = @stream.start_check(data, limit=256)
let report = search.run_async(observe)
~~~

观察函数类型为 `async (Bytes, Array[Int32]) -> @stream.Observation`。每份观察返回稳定的业务状态码、最终值和有序事件。不要把系统时间和可任意合并的网络块当作业务事件。可预期的语法失败可归一化为业务状态，任务取消、超时、基础设施出错则直接抛出。用 `defer` 或应用自己的资源管理关闭队列。域谓词仍然同步，可能在第一次观察之前执行。

无第三方依赖的 JS 入口见[包内示例](../README.mooncakes.md)。本次常规 Wasm 的实际异步应用使用 `moonbitlang/async 0.22.4`。用以下命令创建含两个消费者的固定工作区。

~~~sh
python -B scripts/verify-jsonl.py --out work/first-reader
python -B scripts/verify-jsonl.py --offline --out work/second-reader
~~~

第一次需要固定 Git 对象或联网，第二次仅用缓存。详细读数见 [JSON Lines](../integration/jsonl/) 和[消息队列](../integration/frames/)。Wasm-GC 下完整异步应用未通过验证。工具链在没有导入 async 时拒绝 `async fn main`，引入固定运行时后，连独立的暂停样例也出现模块编译错误。分步核心和[独立调度测试](../integration/endurance/)仍能在该后端运行。

## 为什么提供步骤

一次请求可能跨越多次暂停，回调也可能永不返回。将计划生成、比较、确认、缩减和回放都留在 [MoonBit 核心](../stream/step.mbt)内。同步的 `check` 和异步的 `.run_async` 驱动相同状态转换。只需手工控制调度时可以改用 `poll()`。

1. 取得一个步骤。第一次调用 `step.poll()` 消费这个步骤，返回 `Done(value)` 或 `Observe(data, cuts, send)`。
2. 在接收方完成前保存 `send`，期间允许处理另一场搜索的请求。当前搜索没有第二个待执行请求。
3. 将观察结果交给 `send(result)`，返回下一步。重复调用同一 `poll` 或 `send` 会抛 `Invalid`。切点数组及收到的事件数组均复制。
4. 若请求失败或调用方取消，放弃当前步骤和答复函数，释放应用侧资源。没有全局会话表需要清理，重新检查须重新开始。步骤也不支持跨进程序列化。

步骤只允许单线程依次消费。借出可变数组后，在库接收之前切勿清空或改写它。JS 包装层对已注册的 Promise 在第一个兑现回调中复制事件。若生产者在该回调运行前已改写数组，库无法恢复旧值。

## Node 命令行

用 Node 24.20.0 在完整源码根目录先构建，再在新目录保存失败记录。以下输入含欧元符、内嵌的 U+FEFF、金额和换行。已经有离线试用包时可直接按[试用说明](../scripts/capsule/README.md)执行。

~~~sh
moon build cmd/streambridge --target js --release
node -e "require('node:fs').writeFileSync('amount.bin',Buffer.from('e282acefbbbf31322e35300a','hex'),{flag:'wx'})"
node scripts/stream-cli.mjs check scripts/capsule/web-reader.mjs amount.bin --async --out sample.json
node scripts/stream-cli.mjs replay scripts/capsule/web-reader.mjs sample.json --async
node scripts/stream-cli.mjs replay scripts/capsule/web-fixed.mjs sample.json --async
~~~

在本次运行时，后三条命令退出码依次为 1、1、0。分块数据通过真实的 `ReadableStream.pipeThrough(new TextDecoderStream(...))`。原始接口在一个多字节字符内部切分时，吞掉了字符后的 U+FEFF。对照实现只在首个非空文本开头消费一次签名。该样例来自 [Node 现有报告](https://github.com/nodejs/node/issues/67561)涉及的解码行为，扩展到 Web Streams 后本地复现。其他版本以实际输出为准。这里没有对 Node 上游作改动。

- 只有显式添加 `--async` 才接受异步适配器。观察回调可读取第三个参数 `signal`。进程内 JS API 的信号可选，CLI 始终提供。回调抛错或 Promise 拒绝时，JS 调用方收到异常，CLI 返回 2。
- CLI 使用独立工作线程。主线程从创建它之前起算，涵盖启动、加载本地模块、搜索和接收结果。默认 30 秒，`--timeout-ms` 范围 1 至 600000。即使适配器长时间占用 JS 线程，也不会接受超过期限的成功结果。超时立即通知取消，最多等待 100 毫秒后请求终止。清理函数不能保证一定运行完。文件读取、进程启动、系统调度和阻塞的原生调用仍可能影响总耗时。
- `--out` 只由主线程在收到有效且及时的报告后以独占方式创建。请使用新文件名。工作线程没有权限隔离，只运行可信代码。避免把用户数据、口令或完整日志写到观察结果。
- 进程内 API 没有独立工作线程。长搜索每 128 次观察让出一次事件循环。取消时库可停止等待外部 Promise，已启动的 I/O 仍需适配器协作终止。工具没有对真实网络、子进程回收或多线程共享状态作保证。

## 复核回归

~~~sh
node --unhandled-rejections=strict scripts/async-test.mjs work/api-run
node scripts/async-cli-test.mjs work/cli-run
node scripts/capsule/web-test.mjs
python -B scripts/verify-endurance.py --out work/schedule-run
~~~

上面 Node 程序使用已构建的 JS 桥。首次给各条命令使用新的工作目录。详见[验证方法](VERIFICATION.md)与[耗时和内存](BENCHMARK.md)。
