"""Portable release checks, upstream consumers, mutation testing and measurements.
All scratch directories live below work/. Pinned sources are never edited.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
# Embedded Python may omit the entry script's own directory from sys.path.
sys.path.insert(0, str(ROOT/"scripts"))
from moonprobe_env import use_sdk

PIN = "16926f17d9ca20920cde2ffbb94e3f97da7c00de"
TREE = "e69a1b54a88b6a8f56f8554f584ff06747ab2983"
UPSTREAM = "https://github.com/trail-it/moonstream.git"
TARGETS = ["wasm-gc", "js", "wasm"]


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(name, obj):
    (out / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(label, *args, cwd=ROOT, negative=False):
    result = subprocess.run([str(x) for x in args], cwd=cwd, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=360)
    (out / (label + ".log")).write_text(
        " ".join(map(str, args)) + "\n" + result.stdout + "\n" + result.stderr +
        "\nexit " + str(result.returncode), encoding="utf-8")
    data = result.stdout + "\n" + result.stderr
    if negative:
        require(result.returncode != 0 and re.search(r"failed: [1-9][0-9]*\.", data),
                label + " survived, failed to compile, or did not execute tests\n" + data[-900:])
        return data
    require(result.returncode == 0, label + " failed\n" + data[-1400:])
    return result.stdout.strip()


def fixture():
    repo = cache / "moonstream.git"
    if not repo.exists():
        run("init", "git", "init", "--bare", repo)
    if subprocess.run(["git", "-C", repo, "cat-file", "-e", PIN], capture_output=True).returncode:
        if args.source:
            remote = args.source.resolve()
        else:
            require(not args.offline, "missing MoonStream cache")
            remote = UPSTREAM
        run("fetch", "git", "-c", "credential.helper=", "-C", repo, "fetch",
            "--depth=1", "--no-tags", remote, PIN)
    tree = run("tree", "git", "-C", repo, "rev-parse", PIN + ":core")
    require(tree == TREE, "upstream core tree changed")
    raw = subprocess.check_output(["git", "-C", repo, "archive", "--format=zip", TREE])
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        z.extractall(lab / "upstream")
    if args.offline:
        for rev in ("before", "after"):
            require((cache / "vercel" / (rev + ".ts")).is_file(), "missing " + rev)
    run("verified-upstream", "node", "integration/vercel/prepare.mjs", cache / "vercel")


def controlled_build(directory, filename, src, dst, bridge=False):
    for folder in ("engine", "stream"):
        shutil.copytree(ROOT / folder, directory / folder)
    shutil.copy2(ROOT / "moon.mod", directory)
    path = directory / "stream" / filename
    text = path.read_text(encoding="utf-8")
    require(text.count(src) == 1, "unexpected replacement count " + src)
    revised = text.replace(src, dst)
    path.write_text(revised, encoding="utf-8")
    if bridge:
        shutil.copytree(ROOT / "cmd/streambridge", directory / "cmd/streambridge")
        (directory / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts/stream-probe.mjs", directory / "scripts")
    return {"source": digest(text.encode()), "changed": digest(revised.encode())}


def read_mutations(targets):
    """Run the portable PR controls, then one named test per isolated fault."""
    read = "partial_read.mbt"
    boundary = "boundary.mbt"
    reader = "reader.mbt"
    steps = "read sweep counts pass-through calls"
    adjacent = "bracket an adjacent transition"
    rules = [
        ("alias-reference-cuts", "reference.mbt", "original_cuts: original.cuts.copy(),",
         "original_cuts: original.cuts,", "editing a reference replay"),
        ("no-small-cycle", reader, "request % 3 + 1", "request % 1 + 1",
         "reader checks small requests"),
        ("skip-eof", reader, "ignore(probe(size, 1))", "()",
         "reader checks empty, EOF"),
        ("miss-last-byte", reader, "for i in 0..<size {", "for i in 1..<size {",
         "reader probes every offset"),
        ("unwritten-zero", reader, "expected[off + i].lnot()", "b'\\x00'",
         "reader probes every offset"),
        ("once-repeats", read, "Once(n) => self.calls == n",
         "Once(n) => self.calls >= n", steps),
        ("persistent-stops", read, "self.calls >= n", "self.calls == n", steps),
        ("consume-on-error", read, "if hit {", "if hit {\n      self.index += 1", steps),
        ("missed-late-read", read, "run.calls < at", "run.calls == 0",
         "a shorter replay cannot claim coverage"),
        ("stop-two-apart", boundary, ".abs() == 1", ".abs() <= 2", adjacent),
        ("status-only", boundary, "actual == wanted", "actual.code == wanted.code", adjacent),
        ("merge-failures", boundary, "actual != failure", "actual.code != failure.code",
         "a third observation cannot silently change"),
        ("alias-sample", boundary, "first.events.copy()", "first.events",
         "reused mutable observations"),
        ("alias-oracle", boundary, "expected.events.copy()", "expected.events",
         "the expected rows are frozen"),
    ]
    flags = ("--frozen", "--deny-warn")
    controls = {}
    for target in targets:
        log = run("clean-" + target, "moon", "test", "engine", "stream",
                  "--target", target, *flags, "--target-dir", out / "clean")
        tally = re.search(r"Total tests: (\d+), passed: (\d+), failed: 0\.", log)
        require(tally and tally[1] == tally[2] and int(tally[1]) > 0, "missing clean tests " + target)
        controls[target] = int(tally[1])
        print(target, tally[0], flush=True)

    results = []
    for label, filename, old, new, test in rules:
        directory = out / ("mutant-" + label)
        change = controlled_build(directory, filename, old, new)
        suite = filename.removesuffix(".mbt") + "_test.mbt"
        for target in targets:
            key = label + "-" + target
            log = run(key, "moon", "test", "stream/" + suite, "--target", target,
                      *flags, "--filter", test + "*", "--test-failure-json",
                      cwd=directory, negative=True)
            failures = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
            require("Total tests: 1, passed: 0, failed: 1." in log and len(failures) == 1
                    and failures[0]["filename"] == suite and failures[0]["test_name"].startswith(test)
                    and " FAILED: " in failures[0]["message"], key + ": unexpected failure\n" + log[-900:])
            results.append({"id": label, "file": filename, "target": target, **change,
                            "test": failures[0]["test_name"], "message": failures[0]["message"]})
        print("caught", label, "on", *targets, flush=True)
    save("read-mutations.json", {"controls": controls, "rules": len(rules), "caught": results})
    return {"controls": controls, "readMutations": len(rules), "detections": len(results)}


def mutations():
    rules = [
        ("duplicate", "cuts.mbt", "k <= last", "k < last"),
        ("drop-pairs", "schedule.mbt", "d <= m / 2", "d < m / 2"),
        ("omit-first-event", "check.mbt", "a.events[i] != b.events[i]", "a.events[i] == b.events[i]"),
        ("lose-value", "check.mbt", "a.value != b.value", "a.value == b.value"),
        ("cut-alias", "check.mbt", "original_cuts: bad.copy()", "original_cuts: bad"),
        ("unguarded-domain", "check.mbt", "&& !ok(next.data)", "&& ok(next.data)"),
        ("exhaustion", "reduce.mbt", "if self.visits == self.budget {", "if self.visits > self.budget {"),
        ("partial-fix", "witness.mbt", "original is None && reduced is None", "reduced is None"),
        ("unreachable", "witness.mbt", "if !reachable(a, b)", "if !reachable(a, b) && false"),
        ("lose-column-bit", "schedule.mbt", "words[order[selected] - 1] = code", "words[order[selected] - 1] = code & 254"),
        ("coverage-budget", "check.mbt", "checked >= pairwise_limit", "checked > pairwise_limit"),
        ("skip-smallest-prefix", "prefix.mbt", "n >= 2; n = n - 1", "n >= 3; n = n - 1"),
        ("cross-control", "witness.mbt", "same_bytes && control != other_control", "same_bytes && control != other_control && false"),
        ("signature-only", "check.mbt", "result != Some(accepted)", "result != Some(accepted) && false"),
        ("drop-groups", "json.mbt", "if bounds.length() >= 16 {", "if bounds.length() > 4096 {"),
        ("ignore-reference-name", "reference.mbt", 'read_string(obj, "reference") != self.name',
         'read_string(obj, "reference") != self.name && false'),
        ("reuse-reference-events", "reference.mbt", "events: result.events.copy()", "events: result.events"),
        ("ignore-model-drift", "reference.mbt", "if first != initial {", "if first != initial && false {"),
        ("understate-exact", "exact.mbt", "if total - 1 > budget {", "if total - 1 >= budget {"),
        ("miscount-fixed", "exact.mbt", "(1 << m) - 1 > budget", "(1 << m) - 1 >= budget"),
        ("forget-whole", "reduce.mbt", "try_uncut: allow_empty,", "try_uncut: false,"),
        ("reuse-request", "step.mbt", "self.pending = None", "self.pending = Some(action)"),
        ("reuse-reply", "step.mbt", "    pending = None", "    pending = Some(accept)"),
        ("mutable-events", "step.mbt", "events: result.events.copy()", "events: result.events"),
        ("drop-last-view", "assert_chunks.mbt", "parts.push(data[start:])",
         "if start == 0 { parts.push(data[start:]) }"),
        ("alias-expected", "assert_chunks.mbt", "events: o.events.copy()", "events: o.events"),
        ("accept-unstable", "assert_chunks.mbt", 'report.status != "PASS"', 'report.status == "FAIL"'),
        ("ignore-exhaustive-budget", "assert_chunks.mbt", "&& k < required", "&& k < 0"),
        ("discard-bom", "text.mbt", "ignore_bom=false", "ignore_bom=true"),
    ]
    results = []
    for label, filename, old, new in rules:
        directory = out / ("mutant-" + label)
        change = controlled_build(directory, filename, old, new)
        data = run(label, "moon", "test", "stream", "--target", "wasm-gc",
                   cwd=directory, negative=True)
        results.append({"id":label, "file":filename, "from":old, "to":new, **change,
                        "outcome":"killed", "tests":re.findall(r'\("(.+?)"\) failed:', data)})
    save("mutations.json", results)
    return len(results)


def test():
    pin = json.loads((ROOT / "toolchain.lock.json").read_text())
    versions = run("toolchain", "moon", "version", "--all")
    for tool in ("moon","moonc"):
        require(tool + " " + pin[tool] in versions, "toolchain mismatch " + tool)
    node = run("node", "node", "-v")
    require(node == "v24.20.0", "expected Node 24.20.0")
    fixture()
    run("fmt", "moon", "fmt", "--check")
    counts = {}
    for t in TARGETS:
        run("check-" + t, "moon", "check", "--target", t, "--deny-warn")
        run("build-" + t, "moon", "build", "examples/stream", "--release", "--target", t)
        text = run("units-" + t, "moon", "test", "engine", "stream", "--target", t, "--deny-warn")
        tally = re.search(r"Total tests: (\d+), passed: (\d+), failed: 0", text)
        require(tally and tally[1] == tally[2] and int(tally[1]) >= 105, t + " test count: " + text)
        counts[t] = int(tally[1])
        reference_sample = run("quickstart-"+t,"moon","run","examples/reference","--target",t,
                               "--frozen","--deny-warn").splitlines()
        require(reference_sample == ["Partitions PASS (31 splits)", "Reference FAIL (expected 2, got 1)",
                'Reduced to "o\\ne" with 0 cuts', "Replay FAIL before, PASS after"], "reference quickstart")
        case = json.loads(run("example-" + t, "moon", "run", "examples/stream", "--target", t))
        require(case["status"] == "FAIL" and case["difference"]["kind"] == "VALUE"
                and case["cuts"] == [7], "broken decoder positive control")
    run("package", "moon", "package", "--list")
    version = re.search(r'(?m)^version\s*=\s*"([^"]+)"', (ROOT/"moon.mod").read_text())[1]
    archive = ROOT/"_build/publish"/("3518936226-afk-moonprobe-" + version + ".zip")
    with zipfile.ZipFile(archive) as z:
        files = set(z.namelist())
        require({"stream/moon.pkg", "engine/moon.pkg", "examples/stream/main.mbt", "examples/reference/main.mbt", "README.mooncakes.md",
                 "README.md", "stream/README.md", "engine/README.md",
                 "LICENSE"} <= files, "incomplete package")
        require(not any(re.search(r"^(work|cmd|integration|toolchain|scripts|evidence|\.git)/|credentials\.json", f)
                        for f in files), "nonportable content")
        z.extractall(lab/"probe")
    guide = json.loads(run("packaged-guide",sys.executable,"-B","scripts/verify-consumer.py",
                           "--source","--archive",archive,"--out",out/"guide"))
    require(guide["status"] == "PASS" and guide["archiveSHA256"] == digest(archive.read_bytes())
            and guide["examples"] == 8 and guide["quickstart"] == guide["targets"] and guide["asyncJS"] == "PASS"
            and set(guide["targets"]) == {*TARGETS, "native"} and guide["readme"] == "README.md"
            and len(guide["documentation"]) == 6 and guide["contract"] == guide["targets"], "packaged snippets")
    save("guide.json",guide)
    shutil.copytree(ROOT/"integration/moonstream", lab/"consumer")
    (lab/"moon.work").write_text('members = ["./probe", "./consumer", "./upstream"]\n')
    run("consumer-fmt","moon","fmt","--check","consumer",cwd=lab)
    consumers = {}
    for t in TARGETS:
        report = json.loads(run("consumer-" + t, "moon", "run", "consumer", "--target", t, cwd=lab))
        require(report["status"] == "PASS" and report["cases"] == 28 and report["checked"] == 2152
                and report["accepted"] == 21 and report["rejected"] == 7 and report["leaves"] == 28
                and report["injected"] == {"kind":"EVENT_COUNT","event":1,"cuts":[3,4]}, "consumer " + t)
        consumers[t] = report
    require(all(v == consumers[TARGETS[0]] for v in consumers.values()), "consumer backend disagreement")
    save("consumers.json",consumers)
    run("bridge","moon","build","cmd/streambridge","--target","js","--release","--deny-warn")
    compatibility = []
    for seed in (1, 20261213, 4294967295):
        label = "compat-" + str(seed)
        history = json.loads(run(label, "node", "--stack-size=256", "scripts/step-compat.mjs",
                                 "--golden", ROOT, out/label, seed, "--v050"))
        require(history["status"] == "PASS" and history["mode"] == "golden"
                and history["seed"] == seed, "compatibility seed "+str(seed))
        compatibility.append(history)
    counts_expected = {"cases":3710, "observe":280684, "domain":81246, "attempts":86540}
    require(all(sum(c[k] for c in compatibility) == n for k,n in counts_expected.items()),
            "0.5.0 workload changed")
    save("compatibility.json", compatibility)
    cli = json.loads(run("stream-cli","node","scripts/stream-cli-test.mjs",out))
    require(cli == {"status":"PASS","checked":24},"CLI exit codes")
    ref = json.loads(run("ref-facing", "node","--unhandled-rejections=strict",
                         "scripts/reference-test.mjs", out/"ref-facing"))
    require(ref["status"] == "PASS" and ref["api"] >= 12 and ref["cli"] >= 22
            and ref["embedded"]["minimal"] and ref["embedded"]["cuts"] == [2], "reference API")
    save("reference-api.json", ref)
    sse = json.loads(run("sse-consumer", sys.executable, "-B","scripts/verify-sse.py",
                         "--out",out/"sse", *(["--offline"] if args.offline else [])))
    require(sse["status"] == "PASS" and sse["upstreamTests"] == 6 and sse["cases"] == 10
            and sse["checked"] == 14335 and sse["prefixes"] == 2560
            and sse["reference"]["whole"] == sse["reference"]["bytewise"] == 409, "SSE states")
    save("sse.json",sse)
    prototypes = json.loads(run("prototype-replay",sys.executable,"-B","scripts/sse-history.py",
                                "--out",out/"sse-history",*(["--offline"] if args.offline else [])))
    require(prototypes["status"] == "PASS" and prototypes["revisions"] == 4 and prototypes["cases"] == 2
            and prototypes["results"]["fields"]["partition"] == "PASS"
            and prototypes["results"]["fields"]["checked"] == 511
            and prototypes["results"]["utf8"]["fixedChecked"] == 2047
            and all(r["before"] == "FAIL" and r["fixed"] == "PASS" for r in prototypes["results"].values()),
            "SSE historical repairs")
    save("sse-history.json",prototypes)
    checkpoint = json.loads(run("semantic-checkpoint", sys.executable, "-B","scripts/repair-reference.py",
                              "--out",out/"semantic", *(["--offline"] if args.offline else [])))
    require(checkpoint["status"] == "PASS" and checkpoint["bytes"] == [81,71]
            and checkpoint["cuts"] == [80,0] and checkpoint["partition"]["before"] == "PASS"
            and checkpoint["reference"] == checkpoint["replay"] == dict(before="FAIL",fixed="PASS",current="PASS"),
            "semantic reference regression")
    save("semantic.json",checkpoint)
    save("semantic-witness.json",json.loads((out/"semantic/witness.json").read_bytes()))
    oracle_ref = json.loads(run("reference-oracle",sys.executable,"-B","scripts/verify-reference.py",
                                "--history","--out",out/"ref-oracle"))
    require(oracle_ref["status"] == "PASS" and oracle_ref["cases"] == 7751 and oracle_ref["passes"] == 2039
            and oracle_ref["boundary"] == 28 and oracle_ref["failures"] == oracle_ref["full"]["certified"] == 5712
            and oracle_ref["full"]["gaps"] == 0, "reference minimality")
    require(oracle_ref["rebuilt"] == ["baseline","intermediate","masks"], "historical strategy outputs")
    require(oracle_ref["default"]["gaps"] == 0 and oracle_ref["default"]["certified"] == 5689,
            "default reference quality")
    save("ref-oracle.json",oracle_ref)
    distinct = json.loads(run("distinct-plans",sys.executable,"-B","scripts/verify-distinct.py",
                              "--out",out/"distinct"))
    require(distinct["status"]=="PASS" and distinct["rows"]==2687 and distinct["fullVisits"]==41434
            and distinct["maxVisits"]==4096 and len(distinct["targets"])==3, "exact proposal sequence")
    save("distinct.json",distinct)
    for key in ("budgets","baseline-vs-current","intermediate-vs-current","masks-vs-current"):
        save("ref-"+key+".json", json.loads((out/"ref-oracle"/(key+".json")).read_bytes()))
    async_js = json.loads(run("async-js","node","--unhandled-rejections=strict","scripts/async-test.mjs",out))
    require(async_js["status"] == "PASS" and async_js["checks"] >= 58
            and async_js["strictRejections"] and async_js["maxPlans"] == 8192, "async observations")
    save("async-js.json", async_js)
    async_cli = json.loads(run("async-cli","node","scripts/async-cli-test.mjs",out))
    require(async_cli["status"] == "PASS" and async_cli["checks"] >= 22, "async CLI")
    save("async-cli.json", async_cli)
    web = json.loads(run("web","node","--unhandled-rejections=strict","scripts/capsule/web-test.mjs"))
    require(web["partitions"] == 2529 and web["observedFailures"] == 229
            and web["fixedFailures"] == web["disagreements"] == 0 and web["aborted"], "Web Streams")
    save("web.json", web)
    turns = json.loads(run("turns","node","scripts/bench-turn.mjs"))
    require(turns["status"] == "PASS" and turns["rounds"] == 20, "async timing")
    save("turns.json",turns)
    lines = json.loads(run("jsonl-consumer",sys.executable,"-B","scripts/verify-jsonl.py",
                           "--out",out/"jsonl", *(["--offline"] if args.offline else [])))
    require(lines["status"] == "PASS" and lines["officialTests"] == 10
            and lines["jsonl"]["checked"] == 142 and lines["injected"]["restored"] == "PASS", "JSON Lines")
    require(set(lines["frames"]) == {"js","wasm"} and lines["frames"]["js"]["cancelled"], "frame reader")
    save("jsonl.json",lines)
    endurance = json.loads(run("endurance",sys.executable,"-B","scripts/verify-endurance.py",
                               "--out",out/"endurance","--native","--node-gc"))
    results = endurance["measurements"]
    require(endurance["status"] == "PASS" and set(results) == {"wasm","wasm-gc","native","node-gc"}
            and all(m["searches"] == 372 and m["passed"] == 126 and m["cancelled"] == 123
                    and m["threw"] == 123 and m["calls"] == 194376 and m["resumes"] == 98949
                    for m in results.values()), "async endurance")
    save("endurance.json",endurance)
    repair = json.loads(run("repair-consumer", sys.executable, "-B", "scripts/verify-repair.py",
                            "--out", out/"repair", *(["--offline"] if args.offline else [])))
    require(repair["status"] == "PASS" and repair["checked"] == 583
            and repair["targets"] == ["wasm-gc", "js"], "repair integration")
    save("repair.json", repair)
    history = json.loads(run("repair-history", sys.executable, "-B", "scripts/repair-history.py",
                             "--out", out/"repair-history", *(["--offline"] if args.offline else [])))
    require(history["status"] == "PASS" and history["cut"] == 44 and history["checked"] == 257
            and history["replay"] == {"before":"FAIL","fixed":"PASS","current":"PASS"},
            "repair stability checkpoint regression")
    save("repair-history.json", history)
    utf8 = json.loads(run("utf8", "node", "scripts/utf8-oracle.mjs", out))
    require(utf8["status"] == "PASS" and utf8["cases"] == 1269 and utf8["valid"] == 556
            and utf8["invalid"] == 713 and utf8["badCuts"] == 8, "UTF-8 differential")
    matrix = json.loads(run("utf8-targets", sys.executable, "-B", "scripts/utf8-backends.py",
                            "--input", out/"utf8.json", "--out", out/"utf8-targets"))
    require(matrix["status"] == "PASS" and matrix["corePerBackend"] == 1276
            and set(matrix["targets"]) == set(TARGETS) and matrix["recordsSha256"] == utf8["recordsSha256"]
            and len({matrix["backends"][t]["sha256"] for t in TARGETS}) == 1, "UTF-8 backend drift")
    save("utf8-backends.json", matrix)
    bounds = json.loads(run("edge-cases", "node", "scripts/stream-boundaries.mjs", out/"edge-cases"))
    require(bounds["status"] == "PASS" and bounds["roundtrips"] == 4000
            and len(bounds["cli"]) == 6, "invalid observer boundary")
    save("boundaries.json", bounds)
    pairs = json.loads(run("pairs", "node", "scripts/pairwise-oracle.mjs", out))
    require(pairs["status"] == "PASS" and pairs["synthetic"]["pairwise"]["directed"] == 930
            and pairs["comparisons"][-1]["pairwise"]["complete"] == 8382465, "pair coverage")
    widths = json.loads(run("widths", "node", "scripts/pairwise-widths.mjs", out))
    require(widths["status"] == "PASS" and widths["tested"] == 4095 and widths["plans"] == 58460,
            "pairwise all-length scan")
    prefix = json.loads(run("prefix", "node", "scripts/prefix-oracle.mjs", out))
    require(prefix["status"] == "PASS" and prefix["targeted"] == 114
            and prefix["fullInputMisses"] == 52, "prefix enumeration")
    cost = json.loads(run("node-search", "node", "integration/decoder/search.mjs", out))
    require(cost["status"] == "PASS" and cost["rows"][-1]["pairwise"]["detected"] == 29
            and cost["rows"][-1]["default"]["detected"] == 1, "Node detection comparison")
    preview = json.loads(run("prefix-consumer", sys.executable, "-B", "scripts/preview-lab.py",
                             "--out", out/"preview"))
    require(preview["status"] == "PASS" and preview["independentPlansPerTarget"] == 19898
            and preview["scan"]["finding"]["cuts"] == [2], "preview reproduction")
    save("preview.json", preview)
    shutil.copy2(out/"preview/preview-independent.json", out/"preview-independent.json")
    bom = json.loads(run("node-regression", "node", "integration/decoder/node-regression.mjs", out))
    require(bom["status"] == "PASS" and bom["partitions"] == 32 and bom["defaultFailures"] == 3
            and bom["preserveFailures"] == 0 and bom["witness"]["cuts"] == [1]
            and bom["defaultReplay"]["status"] == "FAIL"
            and bom["preserveReplay"]["status"] == "PASS", "Node regression changed")
    replay = json.loads(run("persisted", "node", "scripts/stream-replay-test.mjs", out))
    require(replay["status"] == "PASS" and replay["rejected"] == 10
            and replay["invalidObserverCalls"] == 0, "invalid record reached observer")
    oracle = json.loads(run("replay-oracle", "node", "scripts/replay-oracle.mjs", out))
    require(oracle["status"] == "PASS" and oracle["reachable"] == 12820
            and oracle["impossibleCuts"] == 13836 and oracle["impossibleBytes"] == 1240,
            "independent replay enumeration")
    goals = json.loads(run("goal-oracle", sys.executable, "-B", "scripts/verify-goals.py",
                           "--out", out/"goals"))
    require(goals["status"] == "PASS" and goals["fixtures"] == 35
            and goals["expectedBudgetErrors"] == 6 and not goals["failures"], "catalog counts")
    shutil.copy2(out/"goals/summary.json",out/"goals.json")
    enums = {}
    for t in TARGETS:
        enum = json.loads(run("enum-oracle-" + t, sys.executable, "-B", "scripts/verify-enum.py",
                              "--target", t, "--out", out/("enum-" + t)))
        require(enum["status"] == "PASS" and enum["fixtures"] == enum["passed"] == 118
                and enum["outside"] == 97 and enum["exhausted"] == 17 and enum["rejected"] == 4
                and enum["engineSHA256"] == goals["engineSHA256"], "enum coverage " + t)
        enums[t] = enum
    require(len({(e["inputsSHA256"], e["probeSHA256"]) for e in enums.values()}) == 1,
            "enum backend disagreement")
    save("enum-oracle.json", enums)
    prop = json.loads(run("props","node","scripts/stream-properties.mjs",out))
    require(prop["status"] == "PASS" and prop["exhaustive"]["nonemptyPlans"] == 16369, "properties")
    vercel_result = json.loads(run("independent","node","integration/vercel/selftest.mjs",cache/"vercel"))
    require(vercel_result == json.loads((ROOT/"integration/vercel/verification.json").read_text()), "JS reference")
    demo = json.loads(run("demo","node","scripts/stream-demo.mjs",cache/"vercel",out/"witness.json"))
    require(demo["newPartitions"] == 8192 and demo["cuts"] == [11], "witness drift")
    save("demo.json",demo)
    save("reference.json",vercel_result)
    killed = mutations()
    unary = out / "single-siblings"
    narrow = controlled_build(unary, "json.mbt", "if bounds.length() >= 16 {",
                              "if bounds.length() > 4096 {", bridge=True)
    run("single-siblings", "moon", "build", "cmd/streambridge", "--target", "js", "--release", cwd=unary)
    wide = json.loads(run("wide", "node", "scripts/bench-wide.mjs", unary))
    cases = wide["total"]
    require(wide["status"] == "PASS" and wide["synthetic"] and wide["excludedCount"] == 10
            and cases["cases"] == cases["before"]["replayed"] == cases["after"]["replayed"] == 315
            and cases["after"]["atTarget"] > cases["before"]["atTarget"]
            and cases["after"]["bytes"] < cases["before"]["bytes"], "wide container reduction")
    save("wide.json", {**wide, "ablation":narrow})
    extra = json.loads(run("wide-random", "node", "scripts/bench-wide.mjs", unary, "--random"))
    varied = extra["total"]
    require(extra["status"] == "PASS" and extra["random"] and extra["markerCounts"] == [2,3,4]
            and varied["cases"] == varied["before"]["replayed"] == varied["after"]["replayed"] == 1152
            and varied["after"]["atTarget"] > varied["before"]["atTarget"]
            and varied["after"]["bytes"] < varied["before"]["bytes"]
            and all(wide[k] == extra[k] for k in ("currentSHA256","baselineSHA256")),
            "multi-marker reduction")
    save("wide-random.json", {**extra, "ablation":narrow})
    variant = out / "byte-only"
    baseline = controlled_build(variant,"reduce.mbt","if self.json_mode { Members }",
                                "if self.json_mode && false { Members }",bridge=True)
    run("baseline","moon","build","cmd/streambridge","--target","js","--release",cwd=variant)
    bench = json.loads(run("timing","node","scripts/bench-stream.mjs",variant,cache/"vercel"))
    save("benchmark.json",{**bench,"ablation":baseline})
    native = json.loads(run("native","pwsh","-NoProfile","-File","scripts/test-stream-native.ps1"))
    require(native["passed"] >= 50 and native["failed"] == 0, "native stream")
    return {"status":"PASS","moon":pin["moon"],"moonc":pin["moonc"],"node":node,"python":platform.python_version(),
            "platform":platform.system(),"arch":platform.machine(),"units":counts,"nativeStream":native,
            "upstreamCommit":PIN,"coreTree":TREE,"archiveSHA256":digest(archive.read_bytes()),
            "distinctCases":distinct["rows"],"sseHistorical":prototypes["cases"],
            "referenceAPI":ref["api"],"referenceCLI":ref["cli"],"referenceCases":oracle_ref["cases"],
            "refCertified":oracle_ref["full"]["certified"],"ssePlans":sse["checked"],
            "semanticBefore":checkpoint["reference"]["before"],
            "asyncAPI":async_js["checks"],"asyncCLI":async_cli["checks"],
            "webPartitions":web["partitions"],"lines":lines["jsonl"]["checked"],
            "goalFixtures":goals["fixtures"],"enumFixtures":enums["js"]["fixtures"],
            "wideCases":cases["cases"] + varied["cases"],
            "repairChecks":repair["checked"],"utf8Cases":utf8["cases"],"nodeDefaultFailures":bom["defaultFailures"],
            "replayAllowed":oracle["reachable"],"replayDenied":oracle["impossibleCuts"] + oracle["impossibleBytes"],
            "utf8CorePerTarget":matrix["corePerBackend"],"pairwiseBudget":pairs["budget"],
            "pairsAtMaxSize":pairs["comparisons"][-1]["pairwise"]["complete"],
            "cliAdapterErrors":len(bounds["cli"]),"unicodeRoundtrips":bounds["roundtrips"],
            "pairwiseLengths":widths["tested"],"prefixTargets":prefix["targeted"],
            "previewPlansPerBackend":preview["independentPlansPerTarget"],
            "repairHistory":history["replay"],
            "cliChecks":cli["checked"],"mutantsKilled":killed,"demo":demo,"seed":20261213}


if __name__ == "__main__":
    use_sdk(ROOT)
    ap = argparse.ArgumentParser()
    ap.add_argument("--read-mutations", nargs="*", choices=(*TARGETS, "native"),
                    help="run core tests and read/replay mutations (default: js wasm-gc)")
    ap.add_argument("--offline",action="store_true")
    ap.add_argument("--source",type=Path,help="local MoonStream git mirror, checked against the same pin")
    ap.add_argument("--out",type=Path)
    args = ap.parse_args()
    cache = ROOT / "work/stream-cache"
    cache.mkdir(parents=True,exist_ok=True)
    if args.out:
        out = args.out.resolve()
        out.mkdir(parents=True,exist_ok=False)
    else:
        out = Path(tempfile.mkdtemp(prefix="stream-",dir=ROOT/"work"))
    lab = out / "consumer-workspace"
    (out/"tmp").mkdir()
    os.environ.update(TMP=str(out/"tmp"),TEMP=str(out/"tmp"),TMPDIR=str(out/"tmp"),
                      GIT_TERMINAL_PROMPT="0",NODE_COMPILE_CACHE=str(cache/"node"))
    print("Logs:",out,flush=True)
    os.environ.update(GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    if args.offline:
        os.environ["GIT_ALLOW_PROTOCOL"] = "file"
    if args.read_mutations is not None:
        summary = read_mutations(args.read_mutations or ("js", "wasm-gc"))
    else:
        summary = test()
    save("summary.json",summary)
    print(json.dumps(summary,ensure_ascii=False))
