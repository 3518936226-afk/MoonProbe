# SSE 的分片与断流检查

服务器发完 `id: A\n\n`，接着只来得及发 `id: B\nretry: 20\ndata: pending\n` 就断开。此时没有新事件，重连时沿用的 ID 仍是 A，等待提示已更新为 20 毫秒。只检查最终事件数组会漏掉这两项状态。

这个独立模块对接 [gaato/mttp_core 0.3.3 的 SseParser](https://github.com/gaato/mttp/blob/3673702af9b49f9620257ce3f5a31cfe0e2845ac/mttp_core/src/sse/parser.mbt#L158-L228)。它是本地的字节解析实验，不发 HTTP 请求。MoonProbe 从当前仓库复制到临时工作区，`moon.mod` 中的模块版本仅用于本地解析。

## 从仓库根目录运行

使用仓库锁定的 MoonBit SDK、Node 24.20.0、Python 3.10+ 和 Git。每次指定新输出目录。

```sh
python -B scripts/verify-sse.py --out work/sse-first
python -B scripts/verify-sse.py --offline --out work/sse-again
```

首次运行会把公开的固定提交取到 `work/stream-cache/mttp.git`。已有包含该提交的本地 Git 仓库时，也可直接离线填充缓存。

```sh
python -B scripts/verify-sse.py --offline --source /path/to/mttp --out work/sse-local
```

脚本核对根树和四个子树，保留上游许可文件，使用 `moon.work` 和 `--frozen` 分别跑 JS 与 Wasm-GC。失败时返回非零退出码。查看输出目录中的 `summary.json`、`inputs.json`、`cases.json` 和各命令的标准输出、错误及退出码。上游 `mttp_core/src/validation.mbt` 在当前 SDK 下可能给出 `write_bytes` 弃用警告。

## 两种问题分别回答

1. **相同字节换种切法，结果会变吗？** 在 `observe.mbt` 的 `observe(data, cuts)` 中，每个方案都新建解析器，依次 `feed` 再 `finish`。输入切点是绝对字节偏移。比较有序事件 `[event,data,id,retry]` 和结束后的 `[last_event_id,reconnection_ms]`，忽略事件落在哪次调用。10 例都先核对手写预期，另显式重放首个 BOM 字节后切开的示例。固定种子 20261213，完整输入每例预算 1536，前缀搜索每例预算 256。每个后端核对 14,335 个完整输入方案，覆盖所有单切和双切，以及 2,560 个前缀方案，访问 247 个可切分终点。多切方案未穷尽。
2. **所有切法都一致，会不会一起算错？** 另加 3 个状态样例，共 13 例。每例从空前缀到 EOF 逐字节取终点，各自作为独立输入。每个后端分别记录 409 份整块快照和 409 份逐字节快照，逐一和 Python 的 `reference` 对照。参考模型每次从头解码、按行解释，不调用上游或 MoonProbe。还检查 `finish` 不补发事件、保留恢复状态，重复关闭及关闭后输入不改变结果。比如 `js-whole.json`、`js-bytewise.json` 与 `js-reference.json` 中，同一案例数组的下标就是前缀字节长度。

## 证据边界

- [WHATWG HTML 9.2.5–9.2.6](https://html.spec.whatwg.org/multipage/server-sent-events.html#event-stream-interpretation) 规定 UTF-8、流首单个 BOM、CR/LF/CRLF、多行数据与空行派发。没有空行时，EOF 丢弃未完成的事件。新 ID 在空行提交，即使没有数据事件。有效的 `retry` 在字段行结束时生效。
- 空 ID 与未设置的区分、单个事件携带的重试提示、等待时间在一小时封顶，均按此库的公开契约建模。参考模型只覆盖这里的短输入，未检查事件大小限制、浏览器事件调度、真实网络重连或 SDK 业务语义。
- 上游已有 [WPT 格式用例的 MoonBit 版本](https://github.com/gaato/mttp/blob/3673702af9b49f9620257ce3f5a31cfe0e2845ac/conformance/src/sse/wpt_test.mbt) 及分片检查。脚本单独运行该包的 6 项测试。这里的 13 例独立编写，其中 BOM 切点参考 [WPT 对应场景](https://github.com/web-platform-tests/wpt/blob/ddd4ca339ca0131f0b22ef8d0962670dafdb215f/eventsource/format-bom-split.any.js)。结果只适用于固定版本和这些测试，不能当作完整 WPT 通过证明。
- 仓库只保留消费者和验证脚本。复验用的上游源码及其测试语料在本地导出。再分发时请核对 [mttp 许可](https://github.com/gaato/mttp/blob/3673702af9b49f9620257ce3f5a31cfe0e2845ac/LICENSE)、[上游 NOTICE](https://github.com/gaato/mttp/blob/3673702af9b49f9620257ce3f5a31cfe0e2845ac/conformance/NOTICE)、[WPT BSD-3-Clause](https://github.com/web-platform-tests/wpt/blob/ddd4ca339ca0131f0b22ef8d0962670dafdb215f/LICENSE.md) 和 [WHATWG 的许可说明](https://github.com/whatwg/html/blob/main/LICENSE)。
