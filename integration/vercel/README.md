# Vercel AI SDK 历史缺陷复现

[上游 #15865](https://github.com/vercel/ai/issues/15865) 记录了流式结构化输出在 Unicode 转义中间分块时的预览解析失败。上游已在 [#16230](https://github.com/vercel/ai/pull/16230) 修复。本适配器用同一份完整 JSON 和相同分块，直接运行修复前后的内部函数 `fixJson`，检查预览能否被标准解析器接受。

| 版本 | 上游文件 | 原始字节数 |
| --- | --- | ---: |
| before | [合并提交的父版本 9f12cd2](https://github.com/vercel/ai/blob/9f12cd24f51b470037467ad6faf686e4b6a9938b/packages/ai/src/util/fix-json.ts) | 8,911 |
| after | [合并版本 81a284b](https://github.com/vercel/ai/blob/81a284b9aff4b60615e1079b9522649a7593de34/packages/ai/src/util/fix-json.ts) | 9,556 |

上游代码版权归 Vercel, Inc.，使用 [Apache-2.0](https://github.com/vercel/ai/blob/81a284b9aff4b60615e1079b9522649a7593de34/LICENSE)。仓库不含上游源码。[sources.mjs](sources.mjs) 固定下载地址、版本、长度和 SHA-256。人工可逐行检查这两个快照，均只定义类型和纯函数，无导入和外部 I/O。仅在原始字节通过校验后，Node 去除类型语法，适配器移除函数声明的导出修饰符，在独立上下文中取得函数。输入数据只作为参数传递。不要将这一加载机制用于未知代码。

## 复现

从仓库根目录使用 Node.js 24.20.0，指定仓库外的缓存目录。首次准备需访问 raw.githubusercontent.com，此后可以离线验证。准备脚本拒绝覆盖校验失败的文件。

```powershell
$cache = 'D:\VAPP\work\moonprobe-vercel'
node integration/vercel/prepare.mjs $cache
node integration/vercel/runner.mjs before $cache eyJhIjoiXHUxMjM0In0= 10
node integration/vercel/runner.mjs after  $cache eyJhIjoiXHUxMjM0In0= 10
node integration/vercel/selftest.mjs $cache
```

命令参数依次为版本、缓存目录、完整 UTF-8 JSON 的标准 Base64、从起点计算的绝对字节切点。多个切点在 PowerShell 中写成 `'8,10'`，无切点用 `-`。切点必须严格递增且在首尾之间。也可从 [runner.mjs](runner.mjs) 导入同步函数 `makeRunner(version, workdir)`，返回的函数接收 `Uint8Array` 和 `number[]`。

- 完整输入先由严格 UTF-8 解码器和 `JSON.parse` 校验。分块时使用流式解码，保留被切开的多字节码点。
- 每块到达后，分别对累计前缀调用原函数并解析其返回值。任一非末尾预览解析失败会报告首次失败的字节位置。完整输入、末尾修复、摘要或参数错误均作为适配错误处理。
- CLI 标准输出仅一行 JSON，`OK` 与 `INVALID_PREVIEW` 均退出 0。适配错误退出 2，库调用抛出异常。Node 可能向标准错误写入类型剥离的实验性 API 警告。
- 此处每次都重新扫描已收到的前缀，适合有界回归输入。所有字节都切分时，累计工作量可随文本长度呈平方增长。

## 实测证据

[原始结果](verification.json) 来自 Windows x64、Node.js 24.20.0。示例的 14 字节原文是 `{"a":"\u1234"}`，第 10 字节后的前缀为 `{"a":"\u12`。旧实现提前保留了尚未完成的转义，修复串无法解析。新实现等到第四个十六进制数字才保留整个转义。

[selftest.mjs](selftest.mjs) 独立枚举此样本 13 个内部字节边界的全部 8,192 种切分。含切点 8、9、10、11 中任一位置的 7,680 种方案在旧版失败，新版全部通过。其余 512 种在两版均通过。脚本还检查 UTF-8 字符内部切分、转义反斜杠、无分块、错误参数、摘要不符及 CLI 退出码。

这些数字仅表示单份输入的切分覆盖，不能推断线上发生率。该测试没有验证每个预览的语义等价性，没有运行完整 SDK、模型或网络流，也没有证明上游采用了本项目。缺陷的发现与修复均属上游。
