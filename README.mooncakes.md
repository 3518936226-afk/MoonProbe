# MoonProbe 可移植库

这是本地源码构建的开发快照，尚未发布。工作区沿用模块号 0.3.1 以复验已有消费者。**注册表的 0.3.1 只有 engine，不含此处的 stream。** 复验这批改动请使用解压得到的源码。此包只含可移植库、测试、示例和许可证。Node 桥、外部集成、性能测试和完整证据位于开发源码目录。

## 第一次运行

已核验的编译器为 MoonBit 1.0.0-rc1+3c0520448。已安装对应 SDK 时，在库根目录执行以下命令。核心库没有第三方运行依赖。

~~~sh
moon test engine stream --target wasm-gc --deny-warn
moon run examples/stream --target wasm-gc
moon run examples/library --target wasm-gc
~~~

[流式示例](examples/stream/main.mbt)故意逐块解码可能不完整的 UTF-8，预期输出 FAIL。它还会用缓存后统一解码的实现回放原始和缩小后的两种输入，两者均应恢复一致。[契约示例](examples/library/main.mbt)生成 16 个不同的测试输入，预期输出 `{"failed":0,"passed":16}`。

## 在另一个项目中离线使用

将本库解压至空目录下的 `probe/`，在旁边创建 `consumer/`。不必向公共注册表请求同号版本。在父目录创建 `moon.work`。

~~~moonbit
members = ["./probe", "./consumer"]
~~~

在 `consumer/moon.mod` 中声明本地模块依赖。

~~~moonbit
name = "example/review"
version = "0.1.0"
import { "3518936226-afk/moonprobe@0.3.1", }
~~~

在 `consumer/moon.pkg` 中导入 stream，包类型选可执行程序。

~~~moonbit
import {
  "3518936226-afk/moonprobe/stream",
}
pkgtype(kind: "executable")
~~~

将下面的例子保存为 `consumer/main.mbt`。观察回调故意模拟仅在第二个字节处切分时漏交付事件的实现。实际项目中应每次新建解析器，依次喂入 `@stream.chunks(data, cuts)` 的返回值并且只结束一次。

~~~moonbit
///|
fn observe(_ : Bytes, cuts : Array[Int32]) -> @stream.Observation {
  {
    code: "OK",
    value: "abc",
    events: if cuts.contains(2) { [] } else { ["committed"] },
  }
}

///|
fn main {
  let r = @stream.check(b"abc", observe) catch { _ => abort("bad input") }
  guard r.status == "FAIL" && r.cuts == [2] else { abort("unexpected witness") }
  let saved = r.to_json().stringify()
  let fixed = @stream.verify_witness(saved, (_, _) => {
    code: "OK",
    value: "abc",
    events: ["committed"],
  }) catch { _ => abort("invalid or unstable replay") }
  guard fixed.status == "PASS" else { abort("regression") }
  let original = @stream.start_verify(saved).run((data, cuts) => {
    observe(data, cuts)
  })
  guard original.status == "FAIL" else { abort("missed original failure") }
  println(fixed.status)
}
~~~

在父目录中运行 `moon run consumer --target wasm-gc`，预期打印 PASS。这个程序检出差异并验证修复，再用同一份记录复验旧故障。JS、Wasm-GC 和 Wasm 均可运行。

## 使用异步回调

使用 JS 目标时，还可以将 `consumer/main.mbt` 替换为以下程序，运行 `moon run consumer --target js`。它验证异步入口和回调类型，没有模拟网络。

~~~moonbit
///|
async fn main {
  let r = @stream.start_check(b"abc").run_async((_, _) => {
    code: "OK",
    value: "",
    events: [],
  })
  println(r.status)
}
~~~

锁定工具链上的 JS 目标可直接运行此入口。Wasm-GC 编译同一入口会报 4037，要求导入 `moonbitlang/async`。库本身不依赖该包。在已有异步应用中可直接使用 `.run_async`，也可以从同步代码用 `.poll()` 接管调度。完整源码的 `integration/jsonl` 提供了常规 Wasm 上真实暂停读取的示例。

## 能力和限制

- [stream](stream/check.mbt) 接受 2 至 4,096 字节的输入。`check` 默认先查逐字节和单切点。`pairwise=true` 优先覆盖切点之间的组合，可能增加分块开销。`check_prefixes` 同时检查不同提前结束位置。`text_chunks` 将字节切分转换为 UTF-8 字符串片段。
- 报告中的 PASS 只表示已尝试的方案与整段对照一致。请另行验证整段语义。仅对稳定 FAIL 记录使用 `verify_witness`。重放使用当前调用者提供的输入域。记录含原始字节和观察值，公开前须脱敏并复验。
- engine 提供有界 JSON Schema 子集。对重复调用先编译再验证，未知或不支持的模式应按错误处理。输入解析拒绝重复键和超过 32 层的嵌套。
- 检查整段也可能出错的实现时，使用 [Reference](stream/reference.mbt)。例如 `let spec = @stream.Reference::new("marker/v1", expected, domain=allowed)`，其中 `expected` 从完整字节计算期望观察，`allowed` 返回该输入能否使用。用 `spec.compare(data, observe, cuts=[2])` 检查一次交付方式。把失败报告保存为 JSON 后调用 `spec.verify(saved, observe)`。格式 2 与分片记录格式 1 各自回放，不能互换。运行前可用 `spec.exact_budget(data, cuts=[2])` 预查精确缩减所需的预算。超过 4,096 个候选时返回 `None`，不会运行观察器。[完整示例](examples/reference/main.mbt)展示一个切分检查通过却漏掉末尾记录的日志读取器。
- [异步接口](stream/step.mbt)提供 `start_check`、`start_prefixes`、`start_replay` 和 `start_verify`。对返回的步骤调用 `.run_async(观察函数)`，或取出每个请求交给外部驱动。一次步骤只能取一次，每个请求只接受一次答复。请由应用管理超时、资源清理和并发。engine 保持同步。许可证为 [Apache-2.0](LICENSE)。
