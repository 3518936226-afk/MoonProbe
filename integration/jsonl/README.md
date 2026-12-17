# 用 MoonProbe 复验 JSON Lines 的异步读取

同一份 JSON Lines 文档可能按任意字节切开。这个独立的 MoonBit 程序用 `@jsonl.each` 逐行收集值，核对事件顺序、已交付的前缀、错误类型和读取边界。它会实际挂起并恢复读取。输入来自内存，未测网络或操作系统管道时延。

## 复现

在 MoonProbe 根目录使用锁定的 MoonBit 工具链、Python 和 Git，给每次运行指定一个新目录。

```sh
python -B scripts/verify-jsonl.py --out work/jsonl-first
python -B scripts/verify-jsonl.py --offline --out work/jsonl-again
```

首次运行按固定提交取得公开源码，缓存到 `work/stream-cache/jsonl.git` 和 `work/stream-cache/async.git`。已有本地仓库时，也可直接从它们的 Git 对象离线读取。此方式忽略工作区改动，不会为本地路径另外建立缓存。

```sh
python -B scripts/verify-jsonl.py --out work/jsonl-local --offline --jsonl-source <jsonl仓库路径> --async-source <async仓库路径>
```

脚本检查 [moonbitlang/jsonl 0.2.1](https://github.com/moonbitlang/jsonl/tree/dbe28c5b21efab23820dced2a2f10944ef77de9a) 和 [moonbitlang/async 0.22.4](https://github.com/moonbitlang/async/tree/00aa493c5a674988dc0f4dc3f9bf0a0e654427ac) 的提交、根树以及核心文件或子树。其后在新建 `moon.work` 中引用本地 MoonProbe 源码，线上 0.3.1 未包含这里使用的异步接口。两个上游均采用 Apache-2.0，本目录仅包含消费者。该集成由 MoonProbe 维护，未获上游采用或独立复核。

脚本先以常规 Wasm 运行 jsonl 自带的 10 项测试，再运行消费者。两步均使用 `--frozen`。它将输入哈希、各步骤输出和退出码、`witness.json` 及 `summary.json` 保存在结果目录。在生成的 `workspace` 中也可以直接运行以下命令。

```sh
moon fmt consumer --check
moon test jsonl --target wasm --frozen
moon run consumer --target wasm --frozen --release
```

## 结果怎么读

- `jsonl` 包含 19 个样例和 142 个非空切分方案。每个样例先执行两次整段观察，每个切分方案再比较两次整段和两次切分观察，共 606 次。短样例覆盖每个单切点和逐字节读取，长样例选取缓存边界附近的单切点及逐字节读取。没有穷举所有分块组合。
- 程序检查 CRLF、空行、跨块 UTF-8、末行无换行、无效行以及异常发生前已经交付的值。行首的 U+FEFF 会触发 JSON 错误，字符串内的 U+FEFF 保留。4 个样例在指定字节处主动抛出 `ReaderClosed`，核对读错误与正常 EOF 的区别，计入上述 19 个样例。
- 读取器每次调用 `_direct_read` 都执行一次 `@async.pause()`。4,226 次暂停对应 3,654 次正长度读取、488 次 EOF 和 84 次预设读错误。每次记录实际大小并断言不跨过切点。1,306 字节的长样例即使整段提交也会读出 1,024 和 282 字节，加一个 EOF。指定切点 1,025 时则读出 1,024、1、281 字节再到 EOF。
- `injected` 是独立的阳性对照。消费者在多次正长度读取后故意丢失最后一个事件。输入 `1\n2` 上，`start_check` 把切点从 `[1,2]` 缩到 `[2]`，报告第 1 个事件缺失，序号从零开始。`start_verify` 复验原始和缩减两种方案，带故障的回调得到 `FAIL`，正常回调得到 `PASS`。这份见证不代表上游缺陷，其读取不计入上述 4,226 次。
- 适配器沿用 async 的默认 `read_until`。实现 `@io.Reader` 时需要 `@io.ReaderBuffer`，上游将其标为内部接口，当前工具链会发出 `alert_internal`。还可看到 JSON 错误构造器可见性提示、上游弃用语法和重复导入警告。升级工具链或 async 时应重新验证接口、读取轨迹及计数。
