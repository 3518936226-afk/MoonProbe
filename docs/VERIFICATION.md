# 如何复验 MoonProbe

## 0.6.0 与 RC3 源码核对

当前源码使用 `moonc v1.0.0-rc3+59b6157b9`。Linux 与 Windows 工具链分别锁定在 [CI](../.github/workflows/ecosystem.yml) 和 [工具链清单](../toolchain.lock.json)。从仓库根目录执行以下命令，示例最后应打印 `Replay FAIL before, PASS after`。

~~~sh
moon check engine stream examples/library examples/stream examples/reference --target all --frozen --deny-warn
moon build engine stream examples/library examples/stream examples/reference --target wasm-gc --frozen --deny-warn
moon test engine stream --target wasm-gc --frozen --deny-warn
moon run examples/reference --target wasm-gc --frozen --deny-warn
~~~

已发布的 0.6.0 和本仓库的 RC3 适配分开核验。检查注册表 ZIP 时使用[原清单](../evidence/releases/0.6.0/archive-files.json)。本地打包加 `--source` 时，仅对[本轮已审核的文件](../evidence/december/rc3/0.6.0.json)采用更新后的摘要，其余仍逐项匹配发行包。RC3 把全私有字段的 `PartialRead` 标记为不透明类型，构造器和读取方法不变。

日常运行 `moon test stream --target js --deny-warn`。`stream/quick_test.mbt` 覆盖快速检查、失稳、32 KiB 的缩减和回放、前缀筛选与越界拒绝。严格观察和回调隔离沿用已有回归。

PR 和主分支在 Linux 的 JS、Wasm-GC、Wasm、Native 上运行核心测试、变异检查、真实 CSV 和 JSON Lines 消费者。修改模块版本或发布清单时，CI 还会按文件核对归档，并运行其中的教程示例。Windows 进程相关改动仍触发专门检查。发布时可手动运行两套完整工作流。运行 `moon package --list` 后，用 `python -B scripts/verify-consumer.py --source --archive _build/publish/3518936226-afk-moonprobe-0.6.0.zip --out work/guide-060` 核对当前归档清单与教程。输出目录需为新目录。

以下记录属于 [v0.4.1 源码](https://github.com/3518936226-afk/MoonProbe/tree/v0.4.1) 和更早版本。请在相应标签的源码中运行 `check-evidence.py`。历史文件摘要不随新代码更新。

## 0.4.1 的复验入口

| 想核实的结论 | 在仓库根目录运行 | 看什么 |
| --- | --- | --- |
| 六份文档可见 | `python -B scripts/verify-portal.py --live 0.4.1` | 发布后在线读取 README 容器，忽略页面预载的脚本数据 |
| 两份上游提案可以复现 | `moon update` 后运行 `python -B scripts/verify-proposals.py --out work/verify-pr` | 核对原始提交、测试失败原因、修复后的结果和打包文件 |
| 每种读取计划交付了什么 | `python -B integration/csv-lab/build.py --out work/lab --export-target js wasm-gc wasm` | `census.json`、独立运行摘要和导出文件摘要 |

使用 Python 3.11+、Git、Node 24 与 MoonBit RC2。设置 `MOON_HOME` 到所用 SDK。首次复验需联网，会执行固定版本的第三方开源代码。每次选择全新输出目录。完整[复验清单](../evidence/releases/0.4.1/README.md)说明测试边界。

注意两个计数口径。下游搜索在确认差异后提前停止。独立枚举则包括每个例子的整段读取，合计每个版本 13,530 个计划。原版仅看最终状态发现 0 条差异，加入事件后有 2,076 个计划未交付预期记录或表头，其中 2,048 个来自同一份 14 字节输入。不能据此估计真实业务故障率。

## 0.4.0 引入的下游检查

按照[下游指南](../integration/downstream/README.md)使用 Python 3.11+、Git 与 MoonBit RC2。在新目录中运行 `python -B scripts/verify-downstream.py --out work/downstream-check --target js`。脚本以打包后的库为输入，对比 CSV 读取器原版与候选修复，另对 JSON Lines 执行原始测试、所有单切点和组合检查。生成的 `summary.json` 分开列出真实实现与模拟回归。运行器不会接受编译失败、超时或错误类型变化作为检出。

[首版清单](../evidence/releases/0.4.0/)和[便携 CI](../.github/workflows/ecosystem.yml)覆盖本轮改动。Windows 主流程继续使用锁定的 RC1。Linux 工作流按 SHA-256 固定 RC2 SDK 和 core。SDK 校验值来自官方文件，core 校验值为下载后独立记录。

## 只想先核对证据

在完整源码根目录执行 `python -B scripts/check-evidence.py`。不需要 Git、网络或 MoonBit。它按 LF 规范化后核对本轮源码和证据编号，验证双重重放与差分结果之间的关系。在另行导出的源码 ZIP 中还会核对 `SOURCE-SHA256.json` 中各文件的原始字节。清单只能识别意外变更和内部不一致，不能证明作者身份，不能替代重新执行。

纯库归档的入口是 [README.mooncakes.md](../README.mooncakes.md)。它与完整源码 ZIP 分开，内含两个库、测试及示例。统一脚本从实际包内提取两段测试接入代码、四段消费者代码和一个 JS 异步入口，逐个运行并检查包内相对链接。[旧快照](../evidence/december/round6/guide.json)有五段，新增的测试导入和测试文件由[新版脚本](../scripts/verify-consumer.py)单独验证。

## 离线交互演示

收到配套 HTML 后可执行 `python -B scripts/check-evidence.py 路径/MoonProbe-Demo.html`，`matchedDemo` 会显示是否匹配 [0.4.0](../evidence/releases/0.4.0/defense.json) 或[早期快照](../evidence/december/round6/defense.json)。命令会核对两次测试的切点、布局和导出记录，并对给出的 HTML 校验摘要。它不会重新启动浏览器。要亲自验证，可参考[一分钟演示](DEFENSE.md)，或在已解压的 Node 试用包旁重建页面。使用新的输出路径以免覆盖已有文件。

~~~powershell
python -B scripts/build-defense.py --capsule work/MoonProbe-Node --out work/new-demo.html
node scripts/defense/smoke.cjs work/new-demo.html work/new-browser-test
~~~

第一行只依赖 Python 标准库和同轮试用包，核对试用包的文件清单后，将五份 MoonBit 编译程序、JS 桥和七份许可说明内嵌到页面。第二行是可选的浏览器测试，需要已安装的 playwright-core 和 Chromium 浏览器。通过环境变量 `PW_BIND` 指向本地 playwright-core 模块目录，`EDGE_PATH` 指向浏览器可执行文件。脚本创建独立目录存放浏览器配置、截图、三个见证文件和结果，检查断网状态、切点、回放、导出内容、预算边界及五种视口宽度。仅使用可信构建。未对其他浏览器作兼容性承诺。

## 浏览器下载与终端回放

在完整评审套件根目录运行 `node replay-download.mjs --samples`。也可将参数换成一个或多个页面原样下载的 JSON 文件。首项 FAIL 表示旧故障重现。最终退出 0 表示所有记录与预期相符，退出 2 表示存在不一致或无法读取的输入。该脚本仅支持演示的三种记录。其他适配器的通用回放见 [regression.mjs 说明](../scripts/capsule/REGRESSION-EN.md)。

- MoonStream 重新运行原版，要求下载对象与本地生成的见证一致。候选程序使用构建时嵌入的同一见证，并重跑全部 502 项前缀计划。候选程序不接收外部任意文件。
- RepairStream 重新运行原版并核对下载记录，然后将此记录交给修复提交及 0.5.0 的两个消费者。
- AB 实验允许更换字节、切点和预算。程序用相同模型重新缩减，再把原文与缩减反例分别交给错误及正确的读取器。见证保存的是已用尝试数。已证明最小时按充分预算重建，否则按尝试数重建。不能反推用户最初填写的预算。

在源码目录中，将 `--capsule` 指向另行解压的完整试用包，运行以下命令。

~~~powershell
python -B scripts/defense/test-replay.py --capsule work/MoonProbe-Node --out work/cross-runtime
~~~

[实测](../evidence/december/round6/cross-replay.json)包含 3 份断网浏览器记录、60 份生成的文件和 11 份异常输入。合成读取器枚举长度 2 到 6 的所有含 AB 的字节串和非空切点集，长度 7、8 按固定步长抽样。2,439 组输入与切点共进行 26,790 次预算试验。该试验检查同一程序不同入口间的结果一致性。数学最小性另由[独立枚举](../integration/reference-oracle/)核对。

## 环境与单一入口

已测环境为 Windows x64、PowerShell 7、MinGW GCC 15.2.0、Python 3.12.10 x64、Node 24.20.0、Git。工具链及归档 SHA-256 在 [toolchain.lock.json](../toolchain.lock.json)，Python 依赖及 wheel 摘要在 [requirements-oracle.txt](../requirements-oracle.txt)。本轮用已安装的锁定版本。可用完整 Git 检出或保留 `SOURCE-SHA256.json` 的原样解压包。后者校验清单中的文件，记录 `source_kind=snapshot` 和空的提交号。不要在解压包中借用上级仓库的提交。仓库应位于 D 盘短路径，沿用原生进程测试约束，终端当前目录为仓库根目录。已安装锁定 SDK 时可设置 MOON_HOME 指向其目录并跳过安装。直接输入 moon 命令时再设置 `$env:PATH="$env:MOON_HOME\bin;$env:PATH"`。Python 脚本会先尝试 MOON_HOME，再检查项目内 toolchain 和 PATH。

~~~powershell
$env:TEMP=$env:TMP=$env:TMPDIR="$PWD\work\tmp"
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
$env:PYTHONDONTWRITEBYTECODE='1'
$env:NODE_COMPILE_CACHE="$PWD\work\node"
$python=(Get-Command python.exe).Source
./scripts/install-toolchain.ps1
./scripts/setup-depth.ps1 -Python $python
./scripts/verify-all.ps1 -Python $python
~~~

默认串行执行原生变异。指定 `-MutationJobs 3` 可启用三个工作线程，允许 1 至 4。CI 使用 3。并行驱动会检查每个测试的开始和结果标识，还会检查进程退出码。原生步骤后运行驱动自测。性能比较见[测量记录](BENCHMARK.md)。

首次完整验证需 GitHub 上游源文件，之后使用 `-Offline` 读取 `work/stream-cache`。脚本保留每次原始日志，新结果目录不可与旧记录重名。若系统只有 MinGW，标准 `moon test --target native` 可能受异步运行时 MSVC 要求阻挡。这里借用 Moon 生成的 C 和黑盒测试驱动，只链接未修改的同步运行时子集，核对每条测试事件、清单和进程退出值。不把该结果推广到异步应用或 MSVC。

[工作流](../.github/workflows/native.yml)在 main 推送、PR 或手动触发时运行上述检查并比较历史基线。恢复测试使用本地替身，不要求安装第二套 SDK。远程状态和产物以该工作流的具体运行记录为准。只有额外的旧版性能比较需要基线来源。源码 ZIP 不含 .git，保留清单时可以运行 verify-all.ps1。要跑历史对照，请检出固定提交或向 compare-engine.py 提供其独立导出目录。

## 首次安装中断后的恢复

[安装器](../scripts/install-toolchain.ps1)先核对两个归档的 SHA-256，临时安装目录位于本工程 `work/sdk-<id>`。只有 core 版本、编译器和原生 bundle 都通过后才启用 `toolchain`。新安装器下载失败留下的 `.part` 会保留，重试时可复用已验证的归档。若旧安装器已留下不完整的 `toolchain`，先保留原目录，在新的源码副本安装。也可用 `-ArchiveDir` 指向已有的两份归档。脚本不覆盖已有安装。

在已安装 PowerShell 7 和 MinGW 的 Windows 工作区运行以下命令。第一条用本地替身模拟下载中断、校验失败、错误版本和原生构建故障。第二条再用锁定的离线归档安装一次，实际检查 Native，并运行 JS 和 Wasm-GC 示例。第二条会保留另一份 SDK，预留足够的磁盘空间。

~~~powershell
./scripts/test-install-toolchain.ps1 -OutDir work/sdk-mock
./scripts/test-install-toolchain.ps1 -OutDir work/sdk-full -ArchiveDir D:\path\to\archives
~~~

[模拟恢复结果](../evidence/december/round6/sdk-mock.json)和[带实装结果](../evidence/december/round6/sdk-install.json)分别为 14 与 15 项，后者包含前 14 项。

## 读取故障与单字节边界的变异检查

在源码根目录使用 MoonBit 1.0.0 RC3、Node 24、Python 3.11+，选择新的输出目录。第一条不需要网络或第三方库。第二条复用[固定依赖和离线缓存](../integration/downstream/README.md)。

~~~sh
python -B scripts/stream-lab.py --read-mutations js wasm-gc wasm native --out work/read-mutations
python -B scripts/verify-downstream.py --delivery --out work/delivery
~~~

第一条在四个后端各跑一次未修改的核心测试。省略目标列表时只跑 JS 和 Wasm-GC。随后每个隔离副本只注入一项错误，只跑能够识别该错误的具名测试。每个后端均须命中以下 14 个变异，共 56 次检出。它们独立于历史全量实验中的 29 条规则。

| 位置 | 注入的错误 |
|---|---|
| `reference.mbt` | 让原始切点和简化切点共享同一数组。清空简化切点后，原始 `[1]` 必须保留，重新序列化后回放仍须报告 `FAIL` |
| `reader.mbt` | 变长请求退化为固定 1 字节、跳过 EOF、单字节核对漏掉最后一字节、用全零初始化导致未写入的零字节误通过 |
| `partial_read.mbt` | 单次故障变成持续、持续故障只发生一次、故障错误消耗短读步骤、只检查是否调用过读取器而漏掉后续未触发的故障 |
| `boundary.mbt` | 相隔两字节就停止、只看终态、把不同失败混为一类、复用可变观察数组、复用可变预期数组 |

在 `fc3cac4` 的旧测试上，最后一种读取故障变异和最后一种边界变异仍能通过。新增断言分别要求提前结束的第二次读取触发 `Unstable`，以及复用数组时仍能正确区分丢行的一侧。变异均为验证测试灵敏度而人为注入。

PR 必跑这两条命令。只有指定测试产生预期断言失败才算检出，编译错误、超时、无匹配用例、测试仍通过都会使检查失败。从 Actions 的 `downstream-regressions` 下载 `read-mutations/read-mutations.json` 查看各规则的源码哈希、测试名及失败信息。第二条命令另有 [moonvar 段内偏移和 CSV 连续故障两项负向对照](../integration/downstream/README.md#检查分段字节源的读取契约)，结果分别在 `delivery/segment-offset/mutant.log` 和 `delivery/repeated-error/mutant.log`。

## 定位某一层

~~~powershell
moon fmt --check
moon test engine stream --target wasm-gc --deny-warn
moon test engine stream --target wasm --deny-warn
moon test engine stream --target js --deny-warn
pwsh -NoProfile -File scripts/test-stream-native.ps1
python -B scripts/verify-reference.py --history --out work/strategy-check
python -B scripts/verify-distinct.py --out work/plan-check
python -B scripts/sse-history.py --out work/sse-replay
python -B scripts/stream-lab.py --offline
python -B scripts/compare-engine.py
~~~

单跑新模块时，尚无缓存则移除 `--offline`。脚本从 Git 提取 [MoonStream 核心](https://github.com/trail-it/moonstream/tree/16926f17d9ca20920cde2ffbb94e3f97da7c00de/core)，核对固定 commit 和 tree，也核对 json_repair 当前和两个历史提交及其 Git 树，另校验 Vercel 两份源代码原始字节。上游旧 derive 语法的弃用警告保留。项目自身三目标检查均启用 deny-warn。

## 试用包不需要开发工具链

将配套的 MoonProbe-Node.zip 完整解压，在子目录运行 `node demo.mjs`，Windows 也可双击 Try.cmd。这个试用包需要 Node.js，已验证版本 24.20.0。它包含已编译的 MoonBit 检查器、两份 MoonStream 消费者、三版 RepairStream 检查点消费者、Node 解码适配器、独立测试、CLI、说明和许可。首次运行不联网，不要求 npm 安装。其他 Node 版本可能不会复现字符丢失，演示会展示实际观察。

[清洁环境试跑](../evidence/december/round6/trial.json)在解压目录清除 MOON_HOME、NODE_PATH 和额外 PATH 搜索路径后运行演示以及 30 个命令行场景。PATH 仅保留 node 所在目录。试用包的标准库 JS 由 MoonBit 编译器生成。[12 个解码用例](../evidence/december/round6/reader-test.json)包括双 BOM、前导字符、四字节字符和空文本等。在 2,529 种分片上，原始观察有 229 次差异，只剥离流首 BOM 的对照实现未见差异。这不能证明适用于任意二进制或无效 UTF-8。

### 多份历史记录

试用包还会从两份真实解码输入生成格式 1 与 2 的失败见证，经 [13 个批量场景](../evidence/december/round6/corpus.json)执行 24 条逐份回放。包含错误文件、仍可复现、签名改变和全部恢复四种状态的混合输入必须保留原顺序。异步超时后下一条仍须运行。见[自测](../scripts/capsule/regression-test.mjs)及[批量入口](../scripts/capsule/regression.mjs)。

## 独立重放一个本地修复实验

统一入口检查未改动的上游。额外的候选修复实验由 CI 紧接着执行。预先缓存上游后，可在任意新路径重放原版、候选版并构建离线试用包。

~~~powershell
python -B scripts/preview-lab.py --out work/preview-new
python -B scripts/preview-candidate.py --baseline work/preview-new --out work/preview-fix
python -B scripts/package-review.py --candidate work/preview-fix --out work/review-new
python -B scripts/repair-reference.py --offline --out work/checkpoint-new
python -B scripts/package-cli.py --baseline work/preview-new --candidate work/preview-fix --reference work/checkpoint-new --out work/trial-new
~~~

候选脚本再次提取固定 Git 树并创建两个副本，在修改前校验文件摘要。它只改变实验目录中的一份副本。[详细方法和结果](../integration/preview/)涵盖 19,898 个原始方案和额外 17,924 个方案。不会将本地实验算作上游发布或第三方采用。

## 验收证据与计数方法

| 检查 | 本机结果 | 能排除的错误与边界 |
|---|---|---|
| [核心与 CLI](../evidence/december/round6/summary.json) | 每个便携目标 55 个引擎测试和 40 个流式测试，Windows Native 两个自定义驱动分别为 55 和 40。另有 24 个 Node CLI 场景及 6 个异常适配器进程 | 同一测试在多个后端执行，不能累加为不同用例。编译、样本数、中文路径、签名改变及失败退出码分别校验。 |
| [语义对照](../evidence/december/round6/semantic.json) | 修复前 128 个分片计划均与整段一致，参考检查失败。三份固定版本、JS 与 Wasm-GC 两种目标 | 独立规则仅适用于给定输入域。原例和缩减例的 5,725 个单切及双切另行检查，未穷举全部切法。 |
| [预查与逐个候选](../evidence/december/round6/distinct.json) | 2,687 次比较，足额预算的 41,434 个提案与 Python 组合枚举完全相同。每次预查也匹配。 | JS、Wasm 和 Wasm-GC 轨迹完全相同。使用故意仅让原计划失败的观察器。 |
| [SSE 历史](../evidence/december/round6/sse-history.json) | 分别使用四次历史提交，两个问题在修复提交上回放均通过 | 发布前原型，添加两处旧序列化入口的兼容方法。未改解析器。 |
| [独立回归包](../evidence/december/round6/review.json) | 三目标各自先通过 116 项，加入测试后只有新测试失败，补丁后通过 117 项 | 临时目录运行，固定上游版本。补丁未提交。 |
| [最小性](../evidence/december/round6/ref-oracle.json) | 7,751 个计划、9 档预算和 28 个阈值测试，5,712 个失败在默认预算和预算 4,096 下均与穷举最小尺寸相同。默认预算认证其中 5,689 项 | Python 以先选择保留字节再确定间隔的方式独立枚举。有限生成域，不能推广成默认预算总能达到最优。 |
| [SSE](../evidence/december/round6/sse.json) | 每个目标 14,335 份完整输入计划和 2,560 份前缀计划。13 个输入共 409 个结束位置，整段、逐字节与 Python 单独建模的状态相同 | 固定版本 JS 和 Wasm-GC。上游投影测试 6 项，未运行完整浏览器套件。 |
| [参考接口](../evidence/december/round6/reference-api.json) | 12 组 JS API 校验及 22 个 CLI 进程 | 区分格式、模型版本、输入域、切点、取消和重放。无整段语义依据时仍应使用分片方式比较。 |
| [同步兼容性](../integration/compat/) | 三个种子、3,710 个历史案例、117 个摘要组 | [新旧成对运行](../evidence/december/round4/paired.json)与[仅运行新版](../evidence/december/round4/compatibility.json)检查结果一致，含 4,096 个连续拒绝。 |
| [异步 API](../evidence/december/round4/async-test.json)与[命令行](../evidence/december/round4/async-cli.json) | 58 项 JS 检查、22 个独立进程场景，未处理的拒绝视为错误 | 超时、并发、主动取消、异常、微任务回收数组、入口模块挂起、完成后剩余句柄和原始证据保护。 |
| [异步消费者](../evidence/december/round4/jsonl.json) | JSON Lines 上游测试 10/10，19 例 142 计划，4,226 次实际暂停。队列在 JS 与 Wasm 逐字段相同 | 主动注入的丢事件与丢帧状态能被缩减和重放。未发现 JSON Lines 上游缺陷。 |
| [调度压力](../evidence/december/round4/endurance.json) | 每个运行器 372 次搜索、194,376 次观察、98,949 次挂起恢复，126 次完成，123 次抛错，123 次取消 | Wasm、Wasm-GC、GNU Native 各执行一次，另在 Node 运行同一份 Wasm-GC 采样。后者不额外算一个目标。 |
| [Web Streams](../evidence/december/round4/web.json) | 2,529 个分片，默认处理 229 个差异，对照 0 | 与同一 Node 版本的同步解码器结果相同。准绳为完整输入一次解码并去除开头一个 BOM。 |
| [前缀检验](../evidence/december/round2/prefix-oracle.json) | 74 次无差异检查，实际 115,974 个非空计划。114 次指定位置触发，52 次只看整段会漏掉 | 双调度、稀疏域、总预算极值、稳定性与复验。刻意触发，不推算线上漏检率。 |
| [MoonStream 预览](../evidence/december/round2/preview.json) | 完整输入通过所有 256 种切法，自动搜索第 53 个方案发现前缀差异。缩至 3 字节和切点 [2] | [独立消费者](../evidence/december/round2/preview-independent.json)每目标枚举 19,898 个方案，含整段。三份原始输出摘要相同。未获上游确认。 |
| [成对覆盖](../evidence/december/round2/pairwise-widths.json) | 输入长度 2 至 4,096 逐一验证，共 58,460 个计划。另有 80 个少一个计划的边界对照 | 阶乘公式独立确定预算。对[重点长度](../evidence/december/round2/pairwise-oracle.json)逐对检查四种组合和检出代价。 |
| [双重回放](../evidence/december/round2/replay-oracle.json) | 2 至 5 字节，字母表 00 和 ff，620 种原始计划。12,820 组可达，15,076 组不可达 | 独立枚举删除字节和切点的操作，另检验 83 组畸形记录与 7 种原始 JSON 异常。并非所有字节串的穷举。 |
| [文本适配](../evidence/december/round2/utf8-backends.json) | 每个便携目标运行 1,276 次核心解码，另有 1 项小数切点由类型转换前拒绝 | [逐行记录](../evidence/december/round2/utf8.json)包含 556 份有效输入、713 份无效输入、8 份错误切点。TextDecoder 参考设置为 fatal、ignoreBOM 均开启。 |
| [RepairStream](../evidence/december/round2/repair.json) | JS 和 Wasm-GC 每目标 10 个样本、583 个计划。另测 226 次逐字节成功更新、11 次拒绝和 3 次恢复 | 补丁缺失为人工注入。另有[历史版本回放](../evidence/december/round2/repair-history.json)每目标 257 个非空计划，旧版触发、修复版与 0.5.0 通过。 |
| [历史引擎差分](../evidence/december/native/independent.json) | python-jsonschema 4.26.0，Draft 2020-12，seed 20261123，100 份 Schema，10,000 对输入，3,733 个生成输入，零分歧 | 固定上游 items 和 type 文件只选 57 项，排除 2,870 项有分类。无意宣称通过整套标准。 |
| [目标目录](../evidence/december/round3/goals.json)和[枚举](../evidence/december/round3/enum-oracle.json) | 35 份目标目录、118 份枚举输入 | 对照 Python 独立计数与实际索引，枚举输出在三个后端逐字节一致。与公开基线的同输入比较见[契约引擎修复](engine-fixes.md)。 |
| [宽 JSON 缩减](BENCHMARK.md) | 315 组固定、1,152 组随机标记 | 同一份构建只切换成组删除。两版各自及交叉重放原始和缩减方案。3 组结果比原来大。 |
| [原生流程](../evidence/december/native/checks.json) | 94 项 Harness、100 项进程检查 | parse_qs 配置不匹配是实际调用差异，不声称 Python 缺陷。 |
| [独立枚举和属性](../evidence/december/round2/properties.json) | 2 至 14 字节共 16,369 个非空切点集合，另有 13 个整段对照。64 组抽样、140 次缩减，其中 64 次预算触顶。180 次失败重放和 180 次修复对照 | JS 位掩码枚举与 MoonBit 组合枚举独立。140 次缩减中只对未触顶的 76 次检查局部极小性。错误写入当次目录的 failure.json。 |
| [消费者](../evidence/december/round2/consumers.json) | 三目标各运行同样的 28 个样本，21 个合法、7 个不完整或无效，2,152 个已检查计划 | 本地解包后作为独立依赖，使用 @json 树核对已完成值。故意漏掉一个事件的对照定位到 [3,4]。 |
| [上游差分](../evidence/december/round2/reference.json) | 单个 14 字节样本全分片，8,192 组中旧版 7,680 个失败，修复版 0 | 只验证被测函数的预览可解析性，整包、跨语言语义等价及生产频率均未知。 |
| [引擎变异](../evidence/december/native/mutations.json)与[流式变异](../evidence/december/round6/mutations.json) | 18 个原生引擎变异和 25 个 Wasm-GC 流式变异全部编译后被测试发现 | 单独的临时副本。编译失败、缺失结果、意外放行均会阻断验证。人工错误与实测故障分开。 |

各轮保留当次记录。参见[首次验证](../evidence/december/stream/)、[第二轮](../evidence/december/round2/)、[第三轮](../evidence/december/round3/)、[第四轮](../evidence/december/round4/)、[第五轮](../evidence/december/round5/)和[第六轮](../evidence/december/round6/)。文件夹中的摘要记录当时打包的字节摘要，最终源码 ZIP 另有逐文件清单。新增代码没有独立发布版本。历史脚本记录的 `source_commit` 是运行时 HEAD，只标明基线。请结合[本轮文件摘要](../evidence/december/sources.json)识别实际内容。原始工作目录保留完整日志，归档移除本机绝对路径。性能见[测量方法](BENCHMARK.md)。
