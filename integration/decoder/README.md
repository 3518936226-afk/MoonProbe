# UTF-8 分块与 Node.js #67561

[Node.js #67561](https://github.com/nodejs/node/issues/67561) 报告了一个真实的流式解码问题。输入 `E2 82 AC EF BB BF` 表示 U+20AC（€）和 U+FEFF。U+FEFF 在这里位于第二个字符，属于正文。按[WHATWG Encoding 的 TextDecoder 规则](https://encoding.spec.whatwg.org/#interface-textdecoder)，默认策略只在首个标量值处处理字节序标记（BOM）。

## 复现

请在仓库根目录使用 **Node.js v24.20.0** 和项目锁定的 MoonBit 工具链。该脚本遇到其他 Node 版本会以非零状态退出，避免把其他发行版的表现归入这次历史复现。

```powershell
moon build cmd/streambridge --target js --release --deny-warn
node integration/decoder/node-regression.mjs work/node-review
```

成功时标准输出是一行 JSON，完整记录另存于 `work/node-review/node-regression.json`。省略目录参数仅输出结果。顶层 `PASS` 表示所有断言符合这次历史行为，内部的 `witness.status = FAIL` 表示找到了真实分片差异。

## 两种分片生成方式

两种方法使用相同的解码器和预先确定的码点，分片方案分别由 MoonBit 调度器和 JavaScript 位掩码生成。

1. [复现脚本](node-regression.mjs) 将六个字节和默认解码器交给公开的 [check / replay](../../scripts/stream-probe.mjs)。每次运行创建一个解码器，逐块传入 `stream: true`，最后空调用刷新。种子 `20261213` 先检查逐字节切分，第二个方案 `[1]` 触发丢字。保存的反例经过 JSON 往返，在默认解码器上重放得到同一 `VALUE` 差异，在保留 BOM 的解码器上通过。
2. 用 JavaScript 位掩码独立穷举内部字节边界。下表每行均含整段输入。上游原报告的 `[2]` 对应 `E2 82 | AC EF BB BF`，默认解码只输出 €。

| 输入 | 默认期望 | 默认异常切点 | 保留 BOM 时的期望与结果 |
| --- | --- | --- | --- |
| € 后接 U+FEFF | 两个字符都保留 | `[1]`、`[2]`、`[1,2]`，共 3/32 | 两个都保留，32/32 |
| 前置 BOM 后接 A | 仅 A | 0/8 | 保留 BOM 和 A，8/8 |
| 两个连续的 U+FEFF | 保留第二个 | 上述三种切法会丢掉两个，共 3/32 | 两个都保留，32/32 |

默认选项为 `fatal: false, ignoreBOM: false`。对照只改变 `ignoreBOM: true`，让解码器原样保留所有 U+FEFF，真实文件头的行为也会随之改变。该选项仅用作对照，脚本没有应用或验证[上游修复提案 #67588](https://github.com/nodejs/node/pull/67588)。问题首报及修复工作归上游，测试结果限于上述运行时与输入，无法推断线上故障率。

## 其他测试的范围

[per-chunk.mjs](per-chunk.mjs) 故意每块新建解码器，[buffered.mjs](buffered.mjs) 跨块复用解码器，两者配合 [input.json](input.json) 展示人工注入的中文截断问题。另有 [UTF-8 对照脚本](../../scripts/utf8-oracle.mjs) 以 `fatal: true, ignoreBOM: true` 验证 MoonBit 的逐块文本输出和非法字节拒绝。两组检查与历史缺陷单独计数。
