# MoonProbe · 流式回归测试与 JSON 契约测试

MoonProbe compares the same bytes under different feed schedules. A failing case can be reduced, saved and replayed in a MoonBit test. Version 0.6.0 includes [stream](stream/assert_chunks.mbt) and [engine](engine/pkg.generated.mbti). The library has no third-party runtime dependencies.

## 用现有项目跑第一条测试

在模块根目录执行 `moon add 3518936226-afk/moonprobe@0.6.0`。旧版 0.3.1 仅提供 engine。向待测包的 `moon.pkg` 添加下面的测试导入。若已有 `for "test"` 段，把导入条目放进去。模块依赖会记录在 `moon.mod` 中。

~~~moonbit
import {
  "3518936226-afk/moonprobe/stream",
} for "test"
~~~

把下面的代码放进同一个包的 `partition_test.mbt`，运行 `moon test --target wasm-gc`。这条测试检查换行符的绝对字节位置。想试一次失败，请保留 `let mut offset = 0` 声明，在 `for part in parts {` 下一行插入 `offset = 0`。再次运行时，预期看到 `MoonProbe FAIL EVENT` 和 `reducedCuts=[2]`。去掉插入的那一行，测试应恢复通过。

~~~moonbit
///|
test "LF positions are absolute across feeds" {
  @stream.assert_chunks(
    b"a\r\nbc\nd",
    parts => {
      let events = []
      let mut offset = 0
      for part in parts {
        for byte in part {
          if byte == b'\n' {
            events.push(offset.to_string())
          }
          offset += 1
        }
      }
      { code: "EOF", value: offset.to_string(), events, }
    },
    expected={ code: "EOF", value: "7", events: ["2", "5"], },
    exhaustive=true,
  )
}
~~~

每次回调都新建解析器，按顺序传入 `BytesView` 并且仅结束一次。`expected` 单独核对原输入整段处理的结果，可发现所有切分方式都答错的情况。`exhaustive=true` 适用于 2 至 14 字节，上例会对照 63 种非空切分。更长的输入默认尝试最多 256 种，可用 `limit` 调整。差异和不稳定都会导致测试失败。断言诊断仅显示类型、位置和调度参数。用户回调抛出的错误会原样传出。

需要保留完整报告时，用 `@stream.start_check(data).run_chunks(observe)`。默认只缩减切点。传入 `domain` 或开启 `json_mode` 后还可缩减原始字节。报告包含载荷，分享前请检查隐私。

## 从库源码运行示例

库包含可移植源码、测试、示例和许可证。完整仓库提供真实项目接入、Node 桥和独立验证工具。在库根目录运行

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
import { "3518936226-afk/moonprobe@0.6.0", }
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

在父目录中运行 `moon run consumer --target wasm-gc`，预期打印 PASS。这个程序检出差异并验证修复，再用同一份记录复验旧故障。JS、Wasm-GC、Wasm 和 Native 均可运行。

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

## 测试按偏移读取的字节源

复用第一节的测试导入，将下例保存为 `reader_test.mbt`。把回调换成待测读取器，并用独立的预期字节替换 `expected`。[test_reader](stream/reader.mbt) 会核对小块、单字节和末尾读取。

~~~moonbit
///|
test "read a byte at any offset" {
  let source = b"abc"
  @stream.test_reader(
    (off, dst) => {
      let n = dst.length().min(source.length() - off)
      for i in 0..<n {
        dst[i] = source[off + i]
      }
      n
    },
    expected=b"abc",
  )
}
~~~

用 [PartialRead 和 sweep_reads](stream/partial_read.mbt) 模拟短读、单次故障和持续故障。对同一输入，若已找到一个成功切点和一个失败切点，可用 [locate_boundary](stream/boundary.mbt) 定位相邻的成功与失败切点。

## 能力和限制

- [stream](stream/check.mbt) 普通分块检查接受 2 至 32,768 字节。前缀和参考检查上限为 4,096 字节。默认严格复查。对确定性解析器可用 `mode=@stream.Quick`，通过时只观察一次，发现差异时复查双方。`check` 默认先查逐字节和单切点。`pairwise=true` 优先覆盖切点之间的组合，可能增加分块开销。`check_prefixes` 同时检查不同提前结束位置。`text_chunks` 将字节切分转换为 UTF-8 字符串片段。
- 报告中的 PASS 只表示已尝试的方案与整段对照一致。请另行验证整段语义。仅对稳定 FAIL 记录使用 `verify_witness`。重放使用当前调用者提供的输入域。记录含原始字节和观察值，公开前须脱敏并复验。
- engine 提供有界 JSON Schema 子集。对重复调用先编译再验证，未知或不支持的模式应按错误处理。输入解析拒绝重复键和超过 32 层的嵌套。
- 检查整段也可能出错的实现时，使用 [Reference](stream/reference.mbt)。例如 `let spec = @stream.Reference::new("marker/v1", expected, domain=allowed)`，其中 `expected` 从完整字节计算期望观察，`allowed` 返回该输入能否使用。用 `spec.compare(data, observe, cuts=[2])` 检查一次交付方式。把失败报告保存为 JSON 后调用 `spec.verify(saved, observe)`。格式 2 与分片记录格式 1 各自回放，不能互换。运行前可用 `spec.exact_budget(data, cuts=[2])` 预查精确缩减所需的预算。超过 4,096 个候选时返回 `None`，不会运行观察器。[完整示例](examples/reference/main.mbt)展示一个切分检查通过却漏掉末尾记录的日志读取器。
- [异步接口](stream/step.mbt)提供 `start_check`、`start_prefixes`、`start_replay` 和 `start_verify`。对返回的步骤调用 `.run_async(观察函数)`，或取出每个请求交给外部驱动。一次步骤只能取一次，每个请求只接受一次答复。请由应用管理超时、资源清理和并发。engine 保持同步。许可证为 [Apache-2.0](LICENSE)。
