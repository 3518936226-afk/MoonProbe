# 分片发生在长度头之后，会丢消息吗？

[示例](main.mbt)从容量为 1 的异步队列读取两条消息。每条消息以一个字节声明后续 UTF-8 正文的长度。输入 `02 41 42 01 5A` 应依次交付 `AB` 和 `Z`。

读完前四字节时，接收方已经知道第二条消息还有一个字节。示例故意加入一个错误版本，每次收到新块就忘掉进度，把 `5A` 当成新的长度头。MoonProbe 将逐字节切分 `[1,2,3,4]` 缩减到 `[4]`，对照结果为 `OK`，错误版本为 `INCOMPLETE`。保留接收状态后，原始和缩减两种切分都恢复正常。这个故障由示例注入。

## 运行

使用完整开发源码。当前依赖声明里的 `0.3.1` 由本地 `moon.work` 解析，注册表的同版本不含这里使用的接口。[JSON Lines 验证脚本](../../scripts/verify-jsonl.py)可准备共享工作区。也可将本目录复制为 `frames/`，与本地 MoonProbe 模块 `probe/`、[moonbitlang/async 0.22.4](https://github.com/moonbitlang/async/tree/00aa493c5a674988dc0f4dc3f9bf0a0e654427ac) 模块 `async/` 并列。在工作区根目录创建 `moon.work`，已有工作区只需补充成员。

```toml
members = ["./probe", "./async", "./frames"]
```

```sh
moon fmt frames --check
moon run frames --target wasm --frozen --release
moon run frames --target js --frozen --release
```

示例默认目标为 Wasm，JS 需要 Node.js。本次使用仓库锁定的 MoonBit 工具链，异步运行时依赖会发出弃用及重复导入提示。示例未覆盖 Wasm-GC、原生平台或真实网络。

## 核对输出

程序自行断言并输出一行 JSON。顶层 `status=PASS` 代表三组检查全部符合预期。

- `witness.status=FAIL` 保存错误实现的反例。`before=FAIL` 和 `after=PASS` 是两次双重回放的结果。
- 第 3 次观察在队列上阻塞，另一项检查启动后将它取消。用队列信号同步，不依赖睡眠时间。`cancelled`、`cleanup`、`concurrent` 和 `consumed` 均为真。取消后原 Step 已消耗，重试应重新调用 `start_check`。另一项检查执行 32 次观察，覆盖全部 15 种非空切分。
- 前缀检查先跑完整输入，第 5 次观察进入较短前缀。队列关闭时的 `ReceiverClosed` 原样传出，`typedQueueError=true`。调用方可以单独处理传输异常，避免把中断计为通过。
