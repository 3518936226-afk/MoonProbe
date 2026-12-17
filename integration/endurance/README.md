# 异步搜索的高预算与并发复验

在仓库根目录使用 Python 3.9+ 和 `toolchain.lock.json` 指定的 MoonBit RC1 工具链，每次给出一个尚不存在的目录。

```sh
python -B scripts/verify-endurance.py --out work/endurance
python -B scripts/verify-endurance.py --out work/endurance-v8 --node-gc
python -B scripts/verify-endurance.py --out work/endurance-all --native --node-gc
```

默认只需 Python 和 MoonBit。脚本把本地 `engine`、`stream` 和本目录的消费者放进新的 `workspace/moon.work`，使用 `--frozen` 构建 Release 产物并以 `moonrun` 分别运行 Wasm 与 Wasm-GC。线上 0.3.1 尚未提供这里的异步 API。脚本不会安装依赖。可在生成的 `workspace` 中直接运行 `moon run probe --target wasm --release --frozen`。

- `--node-gc` 另用 Node 24 运行同一份 Wasm-GC 文件。在每阶段结束处请求一次 GC 并读取 V8 的 `heapUsed`，完成采样后再打印日志。
- `--native` 可单独使用，仅针对 Windows x64 和 MinGW GCC。需要预先构建的 SDK Native core，`MOON_HOME/lib/core/_build/native/release/bundle/json/json.mi` 应已存在。GCC 可通过 `PATH` 或 `MOONPROBE_GCC_BIN` 指定。脚本采用 `moon build --dry-run` 的 MoonBit 编译步骤，用 GCC 链接官方 `runtime.c`、`env.c`、`utf.c`、`backtrace.c` 和本地计量代码。Windows 的完整异步 I/O 运行时需要 MSVC，本实验没有链接它。

## 断言与结果

每个运行器分别执行 372 次 `@stream.start_check(...).run_async`。输入为 4096 字节，每个并发会话有独立的种子、数据和 8192 字符加种子后缀的观察值。检查启用 `pairwise` 且关闭缩减。整段观察两次，每个非空计划再观察两次。

1. 预热 3 次。9 次搜索使用 8192 个非空计划，其中 3 次逐次挂起，3 次交错执行并每 17 次观察挂起，3 次全程立即返回，后者检验深调用是否溢栈。
2. 另外 12 轮各启动 30 个会话，每次搜索 64 个计划，每个观察都挂起。同轮 10 个正常完成，10 个在最后一次观察抛错，10 个在最后一次观察取消。每个会话单独核对终止方式，抛错或取消后返回任何报告都算失败。
3. MoonBit 校验数据标记、切分时机、种子、回调数及完成状态。Python 按阶段独立核对顺序、计数和结束标记。预期每个运行器通过 126 次、抛错 123 次、取消 123 次，共 194376 次回调、98949 次恢复。命令出错或断言不符时退出码非零。

`summary.json` 和单行标准输出给出摘要。各运行器的 `*.stdout` 保留逐阶段记录。其他构建日志可能带有本地路径。内存序列只取 12 轮并发测试，`duringBytes` 在第 5 轮恢复后取样，`afterBytes` 在整批结束后取样。Wasm 记录线性内存容量。Moonrun 没有提供 Wasm-GC 堆读数，此处为 `null`。Native 记录 GNU 链接器重定向的 malloc/free 在 `_msize` 下的差额，未覆盖所有分配。内存值只作趋势观察，不设通过阈值。

本样例使用 RC1 的 `%async` 原语在单线程中轮流恢复挂起的会话，取消由观察器主动触发。结论限于这组有限的内存内任务，不能证明没有泄漏，也未覆盖外部任务取消、操作系统事件循环和多线程安全。
