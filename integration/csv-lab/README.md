# Same CSV, different reads

[Download the offline lab](https://github.com/3518936226-afk/MoonProbe/releases/download/v0.4.1/MoonProbe-CSV.html) · [How the reader is called](../downstream/csv/main.mbt) · [Exact cases and counts](../../evidence/releases/0.4.1/census.json)

Open the HTML locally in a current desktop browser. English and Chinese are available in the top bar. The file embeds two JS builds from MoonBit, one for [mooncsv 0.1.0](https://github.com/moonbitstack/mooncsv/tree/6035bc2da7fdb609e077669590309bc6e6918faf) and one for [the proposed change](https://github.com/moonbitstack/mooncsv/pull/1). It runs the readers on your input.

1. Try `61 0a 62 22` without a header. Click just before the last byte. With cut `[3]` the original reader delivers row `a` before the error. In one read it reports the same error without the row. Compare both with the proposed change.
2. Select the header case `68 0a 78 22`. All eight read plans agree in the original and all miss `h`. An explicit expectation reveals the missing header. A partition test alone cannot catch this.
3. Select one or more cuts and export a test ZIP. Unzip outside an existing MoonBit workspace. Enter `csv-regression` and run `moon test --target js --deny-warn` with MoonBit RC2 and Node. The first run needs Mooncakes. Check `moon tree` for the versions used. A failure is expected on an affected reader and plan.
4. Custom data can be entered as text or 2–64 bytes of hex. The scanner compares whole and split reads. Only the ten preset cases have a trusted expectation. A ZIP checks the **selected plan** and the whole read. Use [the library](../../docs/STREAM.md) for automated searches.

**Keep private data local.** Exported JSON and ZIP files include exact fixture bytes. Use synthetic samples when sharing. This tool models ordered nonempty byte chunks and a bounded synchronous pull reader. It does not model scheduling, cancellation, network errors or throughput.

## 用这份实验回答两个问题

同一个错误码是否意味着交付的记录一定相同？先看四字节示例，再看表头示例。切点是从 0 开始计数的绝对字节位置，允许落在 UTF-8 字符内部。橙色差异要结合预期看。某次切分后多返回了一行，可能恰恰是整段读取时漏掉了它。

想把例子带回自己的代码库，可先选中切点导出测试。替换读取器时，保留完整行的交付顺序、表头和最终错误位置。若只保留退出码，本组错例全部无法检出。自定义输入需另外提供业务预期。

## Rebuild and check

From the repository root use Python 3.11+, Git, MoonBit 1.0.0 RC2 with `MOON_HOME` pointing to that SDK, and Node 24. The first run fetches and executes the [pinned third-party sources](../../scripts/verify-downstream.py). Use a fresh directory for each run.

~~~sh
python -B integration/csv-lab/build.py --out work/lab-first --export-target js wasm-gc wasm
~~~

The default export target is JS. For a rerun after the first build, keep `work/downstream-cache` and reuse the archive.

~~~sh
python -B integration/csv-lab/build.py --offline --out work/lab-again --archive work/lab-first/verified/package/publish/3518936226-afk-moonprobe-0.4.1.zip
~~~

- [Bridge tests](test-real.mjs) compare 20 searches and 144 fixed read sizes with the command-line adapter.
- [Bit masks](test-all-plans.mjs) count every plan including ten whole reads. [A separate driver](independent.mbt.in) calls the same third-party parsers in a workspace without MoonProbe. [Its verifier](independent.py) checks the digest of every result in order on JS, Wasm-GC and Wasm. Both checks use the same manual fixture expectations. Neither establishes correctness on other inputs.
- [Archive tests](test-exports.py) run 11 generated modules against both reader versions. Six original-reader failures per backend must have the expected test diagnostics. The candidate passes all eleven.
- Optional browser check with `playwright-core` installed and `EDGE_PATH` pointing at Edge or Chromium. Set `PW_BIND` to the package directory for a non-default installation. Run `node integration/csv-lab/smoke.cjs work/lab-first/MoonProbe-CSV.html work/lab-browser`. It uses a fresh offline profile, checks both languages, invalid input, the ten presets and real downloads.

The HTML includes source revisions and license notices. The developer scripts and browser dependencies stay outside the Mooncakes package.
