# MoonProbe

Find byte boundaries that break a streaming parser. Save the counterexample and replay it in `moon test`. The library is written in MoonBit and has no third-party runtime dependencies.

[English quickstart](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/QUICKSTART.md) · [中文使用指南](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/GUIDE.md) · [stream API](https://mooncakes.io/docs/3518936226-afk/moonprobe@0.6.0/stream) · [engine API](https://mooncakes.io/docs/3518936226-afk/moonprobe@0.6.0/engine)

## 一分钟运行核心示例

在仓库根目录使用 MoonBit 1.0.0 RC3。`moonc -v` 应显示 `v1.0.0-rc3` 或更新版本。下列示例只依赖 MoonBit 工具链，无需下载第三方项目。

~~~sh
moon run examples/reference --target wasm-gc --frozen --deny-warn
~~~

31 种分块都给出相同结果，但最后一条记录丢了。独立的参考模型期望 2 条，实际只有 1 条。MoonProbe 将输入缩到 `"o\ne"`，无需切点。最后打印 `Replay FAIL before, PASS after`，命令退出 0，表示同一反例能拦截旧错误且修复后通过。[示例源码](examples/reference/main.mbt) · [检查、构建与测试](.github/workflows/ecosystem.yml)

## 真实下游

**同样的 CSV，只改一次读取的字节数，第一行还能读到吗？** 在 [mooncsv 0.1.0](https://github.com/moonbitstack/mooncsv/tree/6035bc2da7fdb609e077669590309bc6e6918faf) 关闭表头，输入 `61 0a 62 22`。按 1 至 3 字节读取时，第一行 `a` 先返回，随后报告第二行语法错误。一次读完，第一行却消失了。[维护者已将修复和回归测试纳入 0.2.1](https://github.com/moonbitstack/mooncsv/pull/1#issuecomment-7981616123)

MoonProbe 对同一份输入尝试不同的字节切法，比较已交付的事件、最终值和错误。发现差异后会缩减切点。提供有效输入域后，还可以缩减字节。适用于解析器、流式 SDK、文件导入工具和协议库。

- [mooncsv](https://github.com/moonbitstack/mooncsv/commit/aaf2a45779e2c8bcc7710507b696e0be63cd44af) 的维护者把修复和测试应用到新版代码，保留了 [97、98、199、200 字节四个边界用例](https://github.com/moonbitstack/mooncsv/blob/aaf2a45779e2c8bcc7710507b696e0be63cd44af/src/boundary_test.mbt)。下方实验仍固定修复前的版本和候选补丁。
- [moonvar 合并的原生测试](https://github.com/moonbitstack/moonvar/pull/1) 检查正短读后是否从正确位置继续写入。两个项目都能直接运行回归测试，无需依赖 MoonProbe。
- 用 MoonProbe 0.6.0 在官方 [moonbitlang/async](https://github.com/moonbitlang/async/pull/748) 发现分次读取文件时的字节覆盖。1,025 字节整读正确，先读 408 字节再调用 `read_all` 时，首个剩余字节从 S 变成 T。修复和原生测试已提交，尚未合并。

## 三分钟复现一次丢行

在**本轮源码根目录**运行，需 MoonBit 1.0.0 RC3、Node 24、Python 3.11+ 和 Git。首次会下载并执行四个固定提交中的 MoonBit 代码。选择新的输出目录。

~~~sh
python -B scripts/verify-downstream.py --delivery --out work/row-check
~~~

**同样的 206 字节，为什么多读一个字节有时能救回一行，有时又会丢掉它？** 原版 mooncsv 首读 97 字节会漏掉机场记录 `00AK`，读 98 字节就能交付。首读 199 字节也能交付，200 字节又漏掉。四次都在第二行报告同一个字段超限错误。候选版四次都交付了第一行。

这条命令从两个区间自动定位相邻切点，写出 `work/row-check/boundary.json` 和 `boundary_test.mbt`，再把同一份测试交给两个版本。原版 9 项中应有 5 项指定失败，候选 9 项全过，验证命令退出码为 0。[查看定位过程、替换 CSV 和独立预期](integration/downstream/README.md)

**只想保留测试？** 复查旧版时，复制[已生成的单文件](evidence/delivery/boundary_test.mbt)到 [mooncsv 0.1.0](https://github.com/moonbitstack/mooncsv/tree/6035bc2da7fdb609e077669590309bc6e6918faf) 的 `src/`，在下游模块根目录执行 `moon test src/boundary_test.mbt --target js --deny-warn`。这 4 项只用下游已有依赖，无需 MoonProbe、Python 或外部 CSV。

**读取器契约测试**　能顺序读完整张表，能否从字段中间读对一个字节？[`test_reader`](stream/README.md#test-a-positional-reader) 只需提供读取回调和预期字节。上面的命令还会在隔离副本里注入段内偏移错误。CSV 表头和两条记录仍正确，按偏移 1 读取却把 `d` 读成 `i`。[查看真实接入和模拟对照](integration/downstream/README.md#检查分段字节源的读取契约)

**短读与 I/O 故障测试**　[PartialRead](stream/README.md#script-short-reads-and-io-failures) 可以让第一次读取最多返回两个字节，第二次抛出指定错误，第三次由调用方决定是否重试。上面的命令同时验证 [moonvar 和 mooncsv 接入](integration/downstream/csv/partial_read_wbtest.mbt)，包括真实 EOF、注入错误和恢复读取。

**自动遍历读取故障**　[`sweep_reads`](stream/README.md#sweep-read-failures) 先数出正常读取次数，再依次让每次读取失败一次或从该次起持续失败。上面的命令会验证 8 种 CSV 分块下的 28 个读取位置，检查重试是否丢行、重复交付或误报 EOF。随后会故意让隔离副本吞掉连续第二次错误，检查测试是否报警。[查看四种后端的变异检查和复现命令](docs/VERIFICATION.md#读取故障与单字节边界的变异检查)。

Mooncakes **0.6.0** 包含 `test_reader`、`PartialRead`、`sweep_reads`、`locate_boundary` 和 `cut_plans`。CSV 原生测试导出脚本随仓库源码提供。

## 第一条分块测试

默认使用 `@stream.Strict` 重复观察。对确定性解析器，在下方断言里添加 `mode=@stream.Quick`，通过的切法只跑一次，遇到差异再复查整段和分块。快速模式可能漏掉偶发行为。普通 MoonBit 搜索和回放支持 32 KiB，前缀与参考检查仍为 4 KiB。

在已有 MoonBit 模块里运行

```sh
moon add 3518936226-afk/moonprobe@0.6.0
```

在待测包的 `moon.pkg` 中添加以下测试导入。已有 `for "test"` 段时只需合并导入项。

```moonbit
import {
  "3518936226-afk/moonprobe/stream",
} for "test"
```

把下面的代码保存为同一包中的 `partition_test.mbt`，执行 `moon test --target wasm-gc`。它会检查换行符的绝对字节位置，并尝试全部 63 种非空切分。

```moonbit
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
```

保留变量声明，在 `for part in parts {` 下一行临时加上 `offset = 0`。再次运行应见 `MoonProbe FAIL EVENT` 和 `reducedCuts=[2]`。删除新增的一行，测试应恢复通过。

## 在真实项目里试用

| 目标 | 运行方法和证据 |
| --- | --- |
| 在现有仓库旁加测试，保持根模块依赖不变 | [独立测试模块](https://github.com/3518936226-afk/MoonProbe/tree/main/integration/downstream)和 [JSONL 巡检器的可选测试提案](https://github.com/bingchen10086/jsonl-inspector/pull/1) |
| 比较实际读取器，导出可运行的测试包 | 从[发行页](https://github.com/3518936226-afk/MoonProbe/releases)下载 `MoonProbe-CSV.html`，离线更改字节切点。也可[从源码构建](https://github.com/3518936226-afk/MoonProbe/tree/main/integration/csv-lab)。 |
| 检查未读完的 JSON 字符串预览 | [MoonStream 三字节复现](https://github.com/trail-it/moonstream/issues/1)和[前缀检查](https://github.com/3518936226-afk/MoonProbe/tree/main/integration/preview) |
| 所有切法都给出同一错误答案 | 测试中提供 `expected`，或用 [Reference](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/REFERENCE.md) 比较独立语义模型。 |
| 为 JSON 工具调用生成边界用例 | [engine 的示例](https://github.com/3518936226-afk/MoonProbe/tree/main/examples/library)和[支持的 JSON Schema 子集](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/support-matrix.md) |

上游提案的处理情况以相应仓库为准。样例使用公开源码和合成数据。全量失败报告及导出的测试包含输入，请先脱敏。

## Reproduce from source

With a MoonBit RC3 toolchain, Git and Python 3.11+, run these commands from a clean checkout. The second command fetches pinned upstream sources and verifies the original and proposed readers. Use a new output directory for each run.

```sh
moon test engine stream --target wasm-gc --deny-warn
python -B scripts/verify-downstream.py --out work/first-run --target js
```

For offline use, the registry ZIP includes test code, examples and `README.mooncakes.md`. The [full checkout](https://github.com/3518936226-afk/MoonProbe) adds real consumers, scripts, an [async guide](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/ASYNC.md), the [Node trial](https://github.com/3518936226-afk/MoonProbe/tree/main/scripts/capsule) and the separate [Windows CLI](https://github.com/3518936226-afk/MoonProbe/blob/main/README.windows.md).

[Verification](https://github.com/3518936226-afk/MoonProbe/blob/main/docs/VERIFICATION.md) · [Actions](https://github.com/3518936226-afk/MoonProbe/actions) · [Contributing](https://github.com/3518936226-afk/MoonProbe/blob/main/CONTRIBUTING.md) · [Apache-2.0](https://github.com/3518936226-afk/MoonProbe/blob/main/LICENSE)
