# Licenses and references

MoonProbe is licensed under Apache-2.0 (see LICENSE), except where a file carries its own license notice. The project includes work developed with Codex assistance.

## Go testing/iotest

[stream/reader.mbt](stream/reader.mbt) adapts the small-read cycle and positional checks from Go 1.24.0 [smallByteReader and TestReader](https://github.com/golang/go/blob/go1.24.0/src/testing/iotest/reader.go#L101-L249). The file carries the Go Authors' copyright notice and [BSD 3-Clause license](https://github.com/golang/go/blob/go1.24.0/LICENSE). The MoonBit version accepts positive short reads, uses a zero count at EOF and checks byte positions in reverse. It excludes the Go Seeker interface.

## partial-io

[stream/partial_read.mbt](stream/partial_read.mbt) ports the synchronous read operations of [partial-io 0.5.4](https://github.com/sunshowers-code/partial-io/tree/d082d7d7859506d81752e688b3ac9f322af2c64c) from Rust to MoonBit. The upstream [operation definitions](https://github.com/sunshowers-code/partial-io/blob/d082d7d7859506d81752e688b3ac9f322af2c64c/src/lib.rs#L111-L137) and [read dispatch](https://github.com/sunshowers-code/partial-io/blob/d082d7d7859506d81752e688b3ac9f322af2c64c/src/read.rs#L84-L97) are MIT licensed. The source includes the full copyright and permission notice so it travels with the package. The first test adapts the upstream example. The port uses typed errors and a copied array with a remaining-step counter. It does not include the async runtime, write side or Rust generator integrations.

## MoonBit toolchain

MoonBit standard library and the four runtime C source files used during building: Copyright International Digital Economy Academy, Apache-2.0 as stated in their headers. These runtime files remain in the locally downloaded toolchain; their source text has not been copied into this repository. Source: https://github.com/moonbitlang/core and https://cli.moonbitlang.com/.

MoonBit compiler and supporting toolchain binaries are official downloads used as build tools. The source-only delivery does not redistribute the compiler. Consult official toolchain terms before redistributing the offline build-tool archives. GCC is an external prerequisite, not part of the source package.

Native FFI ownership annotations follow https://docs.moonbitlang.com/en/stable/language/ffi.html. CLI separation follows https://docs.moonbitlang.com/en/stable/tutorial/cli-quickstart.html. The SHA-256 implementation follows FIPS PUB 180-4; JSON Pointer escaping follows RFC 6901. The code was written for this project and validated with known-answer tests.

Competition reference: https://moonbitlang.github.io/Hackathon2026/. The six visible criteria are recorded in docs/acceptance.md; this project does not assert an official score or award likelihood.

## v0.2 verification dependencies

fixtures/upstream/schema-suite retains original validation fixtures from json-schema-org/JSON-Schema-Test-Suite commit e2a68a15cd490750fd6b95e604e4054d7d978d1f. Copyright Julian Berman; MIT license is included in that directory. No fixture schema, instance or expected verdict is rewritten to claim upstream conformance.

Independent development oracle: python-jsonschema/jsonschema 4.26.0 (MIT), with version/hash-pinned transitive dependencies in requirements-oracle.txt. They are installed in work/oracle-deps and are not linked into the CLI. Their own license files remain with their installed distributions. Official reference: https://python-jsonschema.readthedocs.io/en/stable/validate/.

The chunk-reduction design references Zeller and Hildebrandt, Simplifying and Isolating Failure-Inducing Input (2002). This is an original bounded implementation; no claim of global minimality is made.

## Streaming verification

The harness verifies and loads source from [Vercel AI](https://github.com/vercel/ai/pull/16230) and the [MoonStream parser](https://github.com/trail-it/moonstream/tree/16926f17d9ca20920cde2ffbb94e3f97da7c00de/core) only during development. Both are Apache-2.0 projects. See the pinned [file digests](integration/vercel/sources.mjs) and [consumer instructions](integration/moonstream/README.md). The pure library does not include their implementations, SDKs or compiler. The separate Node demonstration ZIP includes two compiled MoonStream consumers, the MoonBit core notices, applicable licenses and the candidate change description. The original MoonBit scheduler, structural deletion and comparator are in stream/. No remote model or hosted account is needed to run a cached test.

The local preview, checkpoint and patch experiments also use [ZSY2221/json_repair](https://github.com/ZSY2221/moon_json_repair) under Apache-2.0. [The historical consumer](integration/repair-history/README.md) identifies the upstream test and the pinned revisions. The pure library and source ZIP exclude third-party packages and Git caches. The separate offline Node trial ships three compiled consumers of the upstream library. It includes the corresponding Apache-2.0 text in LICENSES/json_repair.txt and source revisions in LICENSES/json_repair-sources.txt. [The Node.js regression](https://github.com/nodejs/node/issues/67561) is exercised through the built-in TextDecoder on the pinned runtime.

[The local preview experiment](integration/preview/README.md) changes two files only in one temporary copy of the pinned Apache-2.0 MoonStream tree. The changes track the end offset of completed value characters and reuse one flush path. Baseline sources, license and the original test suite remain available in the unmodified temporary copy. No upstream endorsement or merged change is implied.

The optional [JSON Lines](integration/jsonl/) and [queue](integration/frames/) consumers build from pinned [moonbitlang/jsonl](https://github.com/moonbitlang/jsonl/tree/dbe28c5b21efab23820dced2a2f10944ef77de9a) and [moonbitlang/async](https://github.com/moonbitlang/async/tree/00aa493c5a674988dc0f4dc3f9bf0a0e654427ac) sources. Both are Apache-2.0. Their licenses are extracted with their sources in the test workspace. The distributions contain the local consumers only. The Web Streams example uses Node's built-in stream and encoding APIs.

The [SSE check](integration/sse/) reads the pinned [gaato/mttp](https://github.com/gaato/mttp/tree/3673702af9b49f9620257ce3f5a31cfe0e2845ac) library and its conformance tests in a separate workspace, retaining the source LICENSE and NOTICE files. This distribution contains our consumer and reference model. No WPT suite or browser is bundled.

The [downstream regression checks](integration/downstream/README.md) fetch [moonbitstack/mooncsv](https://github.com/moonbitstack/mooncsv), [moonbitstack/moonvar](https://github.com/moonbitstack/moonvar) and [moonbitstack/moonknob](https://github.com/moonbitstack/moonknob) under Apache-2.0, and [bingchen10086/jsonl-inspector](https://github.com/bingchen10086/jsonl-inspector) under MIT. The candidate CSV implementation is a proposed modification of mooncsv. Both original and modified workspaces retain the corresponding licenses. The example modules here use the public interfaces. Upstream implementations and the temporary negative control are excluded from the MoonProbe library package.

## OurAirports CSV sample

[OurAirports](https://ourairports.com/data/) releases its data into the public domain. [datasets/airport-codes](https://github.com/datasets/airport-codes/tree/6949c79e74e542492d001477701ccedc8164579b) provides the selection and formatting under the [PDDL](https://opendatacommons.org/licenses/pddl/1-0/). See their [attribution and source notes](https://github.com/datasets/airport-codes/blob/6949c79e74e542492d001477701ccedc8164579b/README.md#license). We include the first 256 data records of that revision in [airport-256.csv](integration/downstream/airport-256.csv). Records 3 and 4 are also embedded in the standalone test and replay evidence. These are parser fixtures only.
