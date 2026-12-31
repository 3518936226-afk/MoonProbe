# 复核同步 API 的历史行为

这一组摘要记录第三轮源码的同步接口。改为逐步驱动后，搜索与重放必须保持回调顺序、字节内容、切点、返回值和异常一致。变更既有语义时应先评估兼容性，保留原数据并解释迁移，勿用新结果直接刷新期望。

## 当前版本的复核

0.5.0 起，前缀已通过输入域判断、仅修改切点或回放字节相同的两份见证时，会复用输入域判断。以种子 1 第 24 个场景为例，回放 `abc` 时第二次调用从重复判断输入域改为观察整块读取。状态依赖调用次数的回调会看到行为变化。4,096 次尝试的压力样例中，连续拒绝 4,075 次，观察 21 次。尝试数和预算耗尽检查不变。

[0.5.0 轨迹](0.5.0)由独立的 [32678d5](https://github.com/3518936226-afk/MoonProbe/commit/32678d5544746233f210a1b0376f88f1c81e5b92) 在 RC3 上生成。用同一工具链构建两版 JS 桥，将下方的 `--golden` 换成该提交的独立根目录，即可对照每个回调并从旧版生成检查点。三个种子合计 3,710 次调用、280,684 次观察、81,246 次域判断、86,540 次缩减尝试。

~~~sh
moon build cmd/streambridge --target js --release
node --stack-size=256 scripts/step-compat.mjs --golden . work/current-1 1 --v050
node --stack-size=256 scripts/step-compat.mjs --golden . work/current-2 20261213 --v050
node --stack-size=256 scripts/step-compat.mjs --golden . work/current-3 4294967295 --v050
~~~

## 复核原始 R3 记录

以下命令在 [60e1b28](https://github.com/3518936226-afk/MoonProbe/tree/60e1b283ab6a90477a65cbbca503918fda8248ed) 的独立目录运行。Windows CI 先用该版桥核对原始 R3 记录，再用当前桥核对 0.5.0 轨迹。

在完整源码根目录，使用锁定的工具链和 Node 24.20.0 执行。每个输出目录都应是新的。

~~~sh
moon build cmd/streambridge --target js --release
node --stack-size=256 scripts/step-compat.mjs --golden . work/traces-1 1
node --stack-size=256 scripts/step-compat.mjs --golden . work/traces-2 20261213
node --stack-size=256 scripts/step-compat.mjs --golden . work/traces-3 4294967295
~~~

检查 3,710 次调用、280,651 次观察、110,284 次域判断及 86,540 次缩减尝试。调用者会改写收到的切点和字节、复用事件数组、故意抛错，或让输入域连续拒绝 4,096 次。回调参数先记录再交给调用者。这里只对拍旧版已经存在的同步入口。异步路径另由[异步测试](../../scripts/async-test.mjs)及[异步消费者](../frames/)验证。

## 与旧版重新对跑

使用同一工具链构建两份源码的 JS 桥。将上面 `--golden` 替换为第三轮源码目录。脚本先在旧版运行每例，再向当前版本交付相同的观察逻辑并逐项核对。成功后，输出目录中的 `checkpoints.json` 应与对应种子的参考数据一致。第三轮控制包的源码 ZIP SHA-256 为 `44e68ce84a0d44cd0d9fd9bfbc7983c78a6cf1c7d9938d7a3031ca4c18a3e660`，JS 桥 SHA-256 为 `7749970cdd6ec7932509bd35c0fc4a115bff16d313062b1a4783b9da88f619b8`。它是本地试验快照。公开 0.3.1 未提供这些同步接口。

## 摘要格式 1

- 每个回调先写入两个小端 32 位整数。第一个是字节数，第二个是切点数，域调用用 −1 表示。之后是原始字节和每个切点的小端无符号 16 位数。有效切点至多 4,095。
- 每个案例结束时把场景和完整结果以 `JSON.stringify([scenario, result])` 写成 UTF-8。前面同样带长度和标记 −2。结果包括异常名、错误消息和计数，字段顺序也是对照的一部分。
- 每 32 例或到达末尾就保存一次独立 SHA-256，三个种子各有 39、38、40 组。失败会保存种子、所在组末尾的场景及计数。末尾场景不一定就是第一处变化，需用成对模式重定位。
- 这些摘要刻画旧版观察行为。两个版本可能犯相同错误，须另行使用独立枚举和外部实现对拍。
