"""Run MoonProbe on small, pinned third-party fixtures. Python 3.11+, Git, moon.

The upstream source stays untouched. All generated files are under --out or
--cache. CSV and JSONL mutations only edit separate disposable copies.
A passing run is local compatibility evidence, not an endorsement.
"""

import argparse
import base64
import csv
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
from string import Template
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "integration/downstream"
PINS = {
    "jsonl": ("bingchen10086/jsonl-inspector",
              "fd9724e07c16b0fdcbe85db0fbb6acff899aad26", "7ee292631ca7e8d206e9cf783c66cc06a19c250e"),
    "csv": ("moonbitstack/mooncsv",
            "6035bc2da7fdb609e077669590309bc6e6918faf", "3b7856fc8e57aa06d4a09da87c1ad3a498b55e20"),
    "candidate": ("3518936226-afk/mooncsv",
                  "2cafd090b13d346ef9a7210f345a1f3898278970", "fdb10cf42364fc12d89d77b09bddbf91b4970903"),
    "moonvar": ("moonbitstack/moonvar",
                "3c225648557c5281ad2982bf7d2a3c21bab86b19", "8cb1a256fd8588e3e59d5f078ddb99d08dcd9b66"),
    "moonknob": ("moonbitstack/moonknob",
                 "851c96a4a251e87c277efd53d4ff37109e68503b", "d8b8f6c20b73202b828288a37a39820ee7d9d92d"),
}
# Exact set of package directories used by the probes. Excludes upstream
# executables, docs tooling, JS adapters, build scripts and example packages.
PACKAGES = {
    "jsonl": {"", "schema"},
    "csv": {"src"},
    "candidate": {"src"},
    "moonvar": {"src/fixed", "src/slice"},
    "moonknob": {"src"},
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_json(path, value):
    path.write_bytes((json.dumps(value, indent=2, sort_keys=True) + "\n").encode())


def git(repo, *args, check=True):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "credential.helper=", "-c", "core.autocrlf=false",
         "-c", "core.hooksPath=" + str(repo / "no-hooks"), *args],
        capture_output=True, timeout=120, check=check,
    )


def pinned_archive(name, pin, cache, offline):
    remote, commit, tree = pin
    mirror = cache / (name + ".git")
    if not mirror.is_dir():
        need(not offline, f"offline cache missing {name}")
        mirror.mkdir()
        git(mirror, "init", "--bare", "--quiet")
    if git(mirror, "cat-file", "-e", commit + "^{commit}", check=False).returncode:
        need(not offline, f"offline commit missing {commit}")
        for _ in range(3):
            result = git(mirror, "fetch", "--no-tags", "--depth=1",
                         "https://github.com/" + remote + ".git", commit, check=False)
            if result.returncode == 0:
                break
        need(result.returncode == 0, f"could not fetch {remote} at {commit}")
    actual = git(mirror, "rev-parse", commit + "^{tree}").stdout.decode().strip()
    need(actual == tree, "unexpected upstream tree " + name)
    return git(mirror, "archive", "--format=zip", commit).stdout


def checkout(name, destination, cache, offline):
    raw = pinned_archive(name, PINS[name], cache, offline)
    destination.mkdir()
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for entry in archive.infolist():
            path = PurePosixPath(entry.filename)
            folder = path.parent.as_posix()
            package = "" if folder == "." else folder
            if entry.is_dir():
                continue
            if entry.filename not in {"moon.mod", "README.md", "LICENSE"}:
                if package not in PACKAGES[name] or not (
                    path.name == "moon.pkg" or path.suffix == ".mbt"
                ):
                    continue
                if name != "jsonl" and path.name.endswith(("test.mbt", "_bench.mbt")):
                    continue
            dest = destination / path
            need(dest.resolve().is_relative_to(destination), "invalid source path")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.read(entry))
    need((destination / "moon.mod").is_file(), "missing manifest " + name)


def install_probe(folder, archive):
    names = ["moon.mod", "LICENSE", "README.md", "README.mooncakes.md",
             "stream/README.md", "engine/README.md"]
    for pkg in ("stream", "engine"):
        names.extend(f.relative_to(ROOT).as_posix() for f in (ROOT / pkg).iterdir()
                     if f.suffix in {".mbt", ".pkg"})
    with zipfile.ZipFile(archive) as z:
        need(len(set(z.namelist())) == len(z.namelist()), "duplicate package files")
        for name in names:
            source = z.read(name)
            need(source.replace(b"\r\n", b"\n") == (ROOT / name).read_bytes().replace(b"\r\n", b"\n"),
                 "local checkout and archive differ at " + name)
            dest = folder / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(source)


def moon(work, label, args, *, failure=False, log_dir=None):
    result = subprocess.run(["moon", *args], cwd=work, timeout=240, capture_output=True)
    text = (result.stdout + result.stderr).decode("utf8", "replace")
    log = (log_dir or work) / (label + ".log")
    log.write_bytes(text.encode())
    need((result.returncode != 0) == failure, f"unexpected result in {log}\n{text[-1000:]}")
    return text if failure or args[0] == "test" else result.stdout.decode("utf8")


def workspace(root, mods, examples):
    root.mkdir()
    for name, path in mods.items():
        shutil.copytree(path, root / name)
    # These pinned, pre-RC3 upstream packages use pub structs with private
    # fields. Leave their code intact. Only exempt that style in these copies.
    for package in ("moonvar/src/slice", "mooncsv/src", "scanner", "scanner/schema"):
        if package.split("/")[0] in mods:
            with (root / package / "moon.pkg").open("ab") as config:
                config.write(b'\nwarnings = "-pub_struct_all_private"\n')
    for name in examples:
        # Do not import a developer’s installed packages, cache or build output.
        dest = root / name
        dest.mkdir()
        for f in (EXAMPLES / name).iterdir():
            if f.suffix in {".mbt", ".pkg", ".mod"}:
                shutil.copyfile(f, dest / f.name)
    members = ["./" + key for key in list(mods) + examples]
    (root / "moon.work").write_bytes(("members = " + json.dumps(members) + "\n").encode())


def row(line, value):
    return 'row/%d/["%s"]' % (line, base64.b64encode(value).decode())


# Independent expectations. No data in this table is read from the decoder.
A = row(1, b"a")
H = 'header/["h"]'
BARE = "BareQuote(line=2, col=2)"
EXPECTED = {
    "quote": (b'a\nb"x,ignored\n', BARE, [A]),
    "reduced": (b'a\nb"', BARE, [A]),
    "two": (b'a\nb\nc"', "BareQuote(line=3, col=2)", [A, row(2, b"b")]),
    "header": (b'h\nx"', BARE, [H]),
    "arity": (b"h\nx\na,b\n", "ArityMismatch(line=3, expected=1, got=2)", [H, row(2, b"x")]),
    "limit": (b"a\n1234", 'Exceeded(kind="field_bytes", limit=3, got=4)', [A]),
    "eof": (b'a\n"unfinished', "UnterminatedQuote(line=2, col=12)", [A]),
    "embedded": (b'h\r\n"x\ny"\r\nz', "EOF", [H, row(2, b"x\ny"), row(4, b"z")]),
    "bytes": (b"\xff\n0\n", "EOF", [row(1, b"\xff"), row(2, b"0")]),
    "no-rows": (b'x"', "BareQuote(line=1, col=2)", []),
}


def check_csv(text, candidate):
    rows = [json.loads(line) for line in text.splitlines()]
    need([r["case"] for r in rows] == list(EXPECTED), "missing, duplicate or reordered cases")
    split_failures, oracle_failures, checked, samples = [], [], 0, 0
    for item in rows:
        case = item["case"]
        payload, outcome, events = EXPECTED[case]
        report, sizes = item["report"], item["fixedSizes"]
        need(base64.b64decode(report["original"], validate=True) == payload, case + " bytes")
        need([r["chunk"] for r in sizes] == list(range(1, len(payload) + 1)), case + " sizes")
        need(all(r["status"] == outcome for r in sizes), case + " outcome or location")
        if any(r["events"] != events for r in sizes):
            oracle_failures.append(case)
        if report["status"] == "FAIL":
            split_failures.append(case)
            need(report["difference"]["kind"] == "EVENT_COUNT", case + " failure signature")
        else:
            need(report["status"] == "PASS" and report["exhaustive"] and
                 report["checked"] == 2 ** (len(payload) - 1) - 1, case + " incomplete")
        checked += report["checked"]
        samples += len(sizes)
    if candidate:
        need(not split_failures and not oracle_failures, "candidate regression")
    else:
        need(split_failures == ["quote", "reduced", "two", "arity", "limit"], "split regression drift")
        need(oracle_failures == ["quote", "reduced", "two", "header", "arity", "limit"],
             "independent oracle drift")
        witness = rows[0]["report"]
        need(base64.b64decode(witness["bytes"], validate=True) == b'a\nb"' and
             witness["cuts"] == [3], "different reduced quote case")
        need([r["events"] for r in rows[1]["fixedSizes"]] == [[A], [A], [A], []],
             "the short reproducer changed")
        need(all(not r["events"] for r in rows[3]["fixedSizes"]), "header behavior changed")
    return dict(cases=len(rows), splitFailures=split_failures, oracleFailures=oracle_failures,
                nonemptySchedules=checked, fixedSizes=samples,
                semanticSHA256=sha(json.dumps(rows, sort_keys=True).encode()))


def check_jsonl(work, target, simulated):
    def test(pkg, failure=False):
        return moon(work, pkg + "-" + target, [
            "test", pkg, "--target", target, "--frozen", "--deny-warn",
        ], failure=failure)

    original = moon(work, "scanner-" + target, [
        "test", "scanner", "scanner/schema", "--target", target, "--frozen", "--deny-warn",
    ])
    need("Total tests: 15, passed: 15, failed: 0." in original, "upstream tests " + target)
    simple = test("single")
    need("Total tests: 1, passed: 1, failed: 0." in simple, "single splits " + target)
    output = test("jsonl", simulated)
    if simulated:
        # Compiler errors, an oracle-only failure, or a timeout cannot kill this mutant.
        need("Total tests: 1, passed: 0, failed: 1." in output and
             "MoonProbe FAIL EVENT event=0 bytes=13" in output and
             "reducedBytes=13 reducedCuts=[4,5]" in output, "wrong negative control")
    else:
        need("Total tests: 1, passed: 1, failed: 0." in output, "partition test " + target)
    return dict(upstream=15, unsplit=True, singleCuts=12, simulated=simulated,
                partitionResult="EXPECTED_DIFFERENCE" if simulated else "PASS",
                reducedCuts=[4, 5] if simulated else [],
                nonemptySchedules=1 if simulated else 4095)


def native_delivery(root, sources, reader, generated, test_count):
    # No project dependency in this workspace, even as a local override.
    mods = {k: sources/k for k in ("moonknob", "moonvar")}
    mods["mooncsv"] = sources/reader
    workspace(root, mods, [])
    for test in (EXAMPLES / "native").glob("*_test.mbt"):
        shutil.copyfile(test, root/"mooncsv/src"/test.name)
    shutil.copyfile(root.parent/"boundary_test.mbt", root/"mooncsv/src/boundary_test.mbt")
    result = subprocess.run(["moon", "test", "mooncsv/src", "--target", "js",
                             "--frozen", "--deny-warn", "--test-failure-json"], cwd=root,
                            timeout=240, capture_output=True)
    log = (result.stdout + result.stderr).decode("utf8")
    (root/"native.log").write_bytes(log.encode())
    expected = {
        **generated,
        "whole read keeps the first row": "missing a before BareQuote(2,2)",
        "whole read keeps the header": "missing h before BareQuote(2,2)",
        "read size preserves the prefix before a field limit":
            "read 199 kept 00AK but 200 and 206 dropped it before field_bytes(32,33)",
    } if reader == "csv" else {}
    failures = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    passed = test_count - len(expected)
    need((result.returncode != 0) == bool(expected) and len(failures) == len(expected)
         and f"Total tests: {test_count}, passed: {passed}, failed: {len(expected)}." in log,
         f"{reader}: unexpected native test outcome\n{log[-1000:]}")
    actual = {f["test_name"]: f["message"].split(" FAILED: ")[-1] for f in failures}
    need(actual == expected, f"{reader}: unexpected native diagnostics {actual}")
    return {"exit": result.returncode, "passed": passed, "failed": len(expected)}


DELIVERY_CASES = {
    "normal": (b"a\nb\n", "EOF", [A, row(2, b"b")]),
    **{k: EXPECTED[k] for k in ("quote", "reduced", "header", "no-rows")},
}


def compare_delivery(cases, original):
    # Score status and delivery on the exact same calls. Compilation, the
    # separate strict reduction and replay are excluded from these timings.
    summary = {}
    for strategy in ("whole", "single", "bounded"):
        calls = missed = 0
        failures, signatures, disagreement, elapsed = [], set(), [], 0
        for i, ((name, (data, status, events)), case) in enumerate(
                zip(DELIVERY_CASES.items(), cases, strict=True), 1):
            need(base64.b64decode(case["bytes"]) == data and case["header"] == (name == "header"),
                 "unexpected fixture or dialect "+name)
            group = case[strategy]
            groups = group["groups"]
            n = sum(g["n"] for g in groups)
            budget = {"whole": 1, "single": len(data)-1, "bounded": min(8, 2**(len(data)-1))}
            need(n == budget[strategy], strategy+" read budget "+name)
            calls += n
            elapsed += group["ms"]
            if len(groups) > 1:
                disagreement.append(i)
            for g in groups:
                need(g["status"] == status, name+" terminal result changed")
                if g["events"] != events:
                    need(not g["events"] and events, name+" unexpected delivered records")
                    missed += g["n"]
                    failures.append(i)
                    signatures.add(events[0].split("/")[0]+" missing before "+status)
            if name == "header":
                need(len(groups) == 1, "header outcomes must agree on every plan")
        need(failures == ([2, 3, 4] if original else []), strategy+" cases changed")
        need(disagreement == ([2, 3] if original and strategy != "whole" else []),
             strategy+" inconsistent chunk behavior")
        expected_misses = {"whole": 3, "single": 15, "bounded": 13}
        need(missed == (expected_misses[strategy] if original else 0),
             strategy+" changed missing-read count")
        summary[strategy] = dict(cases=len(cases), calls=calls, terminalMismatches=0, disagreement=disagreement,
                                 affected=failures, missedReads=missed,
                                 signatures=sorted(signatures), ms=round(elapsed, 4))
    return summary


def first_column(events):
    return [base64.b64decode(json.loads(e.split("/", 2)[2])[0]).decode() for e in events]


# Unmodified data records 1..256 (without the header), see README for provenance.
AIRPORT_SHA = "e9adde590b399e4f56b91cb4a261a31d8f5cbd17f5f75152a436fef80c1b2843"


def airport_oracle(data, cap):
    """Independent of the MoonBit reader. These records have one physical line each."""
    events = []
    for line, fields in enumerate(csv.reader(io.StringIO(data.decode(), newline=""), strict=True), 1):
        if any(len(field.encode()) > cap for field in fields):
            return f'Exceeded(kind="field_bytes", limit={cap}, got={cap+1})', events
        parts = [base64.b64encode(field.encode()).decode() for field in fields]
        events.append(f"row/{line}/" + json.dumps(parts, separators=(",", ":")))
    return "EOF", events


def boundary_case(data, cap):
    """The export adapter expects two headerless records, one per physical line."""
    need(0 < cap and len(data) <= 32768, "positive field limit and at most 32768 bytes required")
    lines = data.splitlines(keepends=True)
    need(len(lines) == 2 and all(line.rstrip(b"\r\n") for line in lines),
         "expected two nonempty single-line CSV records")
    status, events = airport_oracle(data, cap)
    need(status != "EOF" and len(events) == 1, "only the second record may exceed the field limit")
    fields = [base64.b64decode(x) for x in json.loads(events[0].split("/", 2)[2])]
    return dict(data=data, anchor=len(lines[0]), cap=cap, status=status, events=events, fields=fields)


def mbt_bytes(raw):
    # Keep printable ASCII readable. Escape quotes, interpolation and UTF-8 as bytes.
    return 'b"' + ''.join(chr(c) if 32 <= c < 127 and c not in (34, 92)
                          else f"\\x{c:02x}" for c in raw) + '"'


def export_boundary(out, case, pairs):
    """Render one self-contained file from the observed offsets and the independent oracle."""
    cap = case["cap"]
    need(len(pairs) == 2, "expected a bracket on each side of the completed row")
    tests, failures = [], {}
    for pair in pairs:
        good, bad = pair["passing"], pair["failing"]
        need(abs(good - bad) == 1, "non-adjacent first reads")
        print(f"boundary: {good} PASS / {bad} FAIL ({pair['calls']} reads)")
    for cut in sorted({p[side] for p in pairs for side in ("passing", "failing")}):
        name = f"deliver row 1 with first read {cut}"
        if any(cut == p["failing"] for p in pairs):
            failures[name] = (f"missing row 1 after first read of {cut} bytes "
                              f"before field_bytes({cap},{cap+1})")
        tests.append(f'///|\ntest "{name}" {{\n  check_boundary_read({cut})\n}}')
    template = Template((EXAMPLES/"native/boundary_test.mbt.in").read_text(encoding="utf8"))
    generated = template.substitute(data=mbt_bytes(case["data"]), cap=cap, got=cap+1,
        fields=",\n    ".join(map(mbt_bytes, case["fields"])), tests="\n\n".join(tests))
    target = out/"boundary_test.mbt"
    target.write_bytes(generated.encode())
    write_json(out/"boundary.json", dict(pairs=pairs, bytes=len(case["data"]), fieldLimit=cap,
        inputSHA256=sha(case["data"]), testSHA256=sha(target.read_bytes()),
        terminal=case["status"], expected=case["events"], failureEvents=[]))
    return failures, len(tests)

def compare_airports(samples, blocks, original):
    summary = {}
    for block_id, (data, sample) in enumerate(zip(blocks, samples, strict=True), 1):
        need(base64.b64decode(sample["bytes"]) == data, "airport block changed")
        for cap, case in zip((16, 32, 16 * 1024 * 1024), sample["cases"], strict=True):
            need(case["limit"] == cap, "airport policy changed")
            status, expected = airport_oracle(data, cap)
            loses = original and status != "EOF" and bool(expected)
            for method in ("single", "fixed", "pairwise"):
                agg = summary.setdefault(str(cap), {}).setdefault(method, dict(
                    calls=0, missedReads=0, lostRows=0, affected=[], firstDifference=[],
                    terminalMismatches=0, ms=0.0))
                groups = case[method]["groups"]
                need(sum(g["n"] for g in groups) == 32, "unequal airport read budget")
                need(groups[0]["events"] == ([] if loses else expected),
                     f"block {block_id}: whole read disagrees with reference")
                agg["calls"] += 32
                agg["ms"] += case[method]["ms"]
                if loses:
                    agg["affected"].append(block_id)
                if len(groups) > 1:
                    agg["firstDifference"].append([block_id, groups[1]["first"]])
                for g in groups:
                    need(g["status"] == status, f"block {block_id}: wrong terminal result")
                    got = g["events"]
                    if got != expected:
                        need(loses and got == expected[:len(got)],
                             f"block {block_id}: {method} wrong prefix")
                        agg["missedReads"] += g["n"]
                        agg["lostRows"] += (len(expected) - len(got)) * g["n"]
                if loses and method in ("fixed", "pairwise"):
                    need(any(g["events"] == expected for g in groups),
                         f"block {block_id}: bytewise delivery not recovered")
    for policy, methods in summary.items():
        for method, agg in methods.items():
            agg["ms"] = round(agg["ms"], 4)
            print(f"  cap={policy} {method}: {agg['calls']} reads, "
                  f"missing={agg['missedReads']} divergent={len(agg['firstDifference'])}")
    return summary


def verify_limit(probe, pair, saved):
    # Replay the exact same input and both cut plans on the second build.
    report, replay = probe["report"], probe["replay"]
    want = "FAIL" if saved is None else "PASS"
    need(report["status"] == replay["status"] == want, "airport search or replay")
    if saved is None:
        status, rows = airport_oracle(pair, 32)
        need(base64.b64decode(report["original"]) == base64.b64decode(report["bytes"]) == pair
             and report["difference"] == dict(kind="EVENT_COUNT", event=0, control=status,
                 observed=status, expectedItem=None, actualItem=rows[0])
             and report["cuts"] == [199], "airport witness differs from native regression")
    for stage in ("original", "reduced"):
        need(replay[stage] == (report["difference"] if saved is None else None),
             "airport failure changed in replay")
    return report


def delivery_inputs(custom, cap):
    raw = (EXAMPLES / "airport-256.csv").read_bytes()
    need(sha(raw) == AIRPORT_SHA, "unexpected airport CSV snapshot")
    lines = raw.splitlines(keepends=True)
    blocks = [b"".join(lines[i:i+8]) for i in range(0, len(lines), 8)]
    pair = lines[2] + lines[3]
    data = pair
    if custom:
        with custom.open("rb") as f:
            data = f.read(32769)
    return blocks, pair, boundary_case(data, cap)


def check_segment_offset(work, sources):
    """The CSV reads start at segment boundaries. Only the positional probe should fail."""
    mods = {k: sources/k for k in ("probe", "moonknob", "moonvar")}
    workspace(work, {**mods, "mooncsv": sources/"csv"}, ["csv"])
    source = work/"moonvar/src/slice/source.mbt"
    text = source.read_text(encoding="utf8")
    start = "let mut pos = offset"
    need(text.count(start) == 1, "moonvar segment offset anchor changed")
    source.write_bytes(text.replace(start,
        "let mut pos = if idx == 0 { 0L } else { self.ends[idx - 1] }").encode())
    log = moon(work, "mutant", ["test", "csv/reader_wbtest.mbt", "--target", "js",
                                "--frozen", "--deny-warn", "--test-failure-json"], failure=True)
    failures = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    need("Total tests: 2, passed: 1, failed: 1." in log and len(failures) == 1
         and failures[0]["filename"] == "reader_wbtest.mbt"
         and failures[0]["test_name"].startswith("mooncsv delivers quoted fields")
         and failures[0]["message"].endswith(
             " FAILED: MoonProbe read_at offset=1 capacity=2 byte=1 expected=100 actual=105"),
         "expected only the intra-segment read to fail\n" + log[-900:])
    print("simulated moonvar: aligned CSV passed, offset 1 expected d, got i")


def check_repeated_error(work, sources):
    """Simulate the second consecutive byte-source error being mistaken for EOF."""
    mods = {k: sources/k for k in ("probe", "moonknob", "moonvar")}
    workspace(work, {**mods, "mooncsv": sources/"csv"}, ["csv"])
    reader = work/"mooncsv/src/source_reader.mbt"
    text = reader.read_text(encoding="utf8")
    for old, new in [
        ("priv mut eof : Bool", "priv mut eof : Bool\n  priv mut interrupted : Bool"),
        ("eof: false,", "eof: false,\n    interrupted: false,"),
        (r'err => raise InvalidDialect("byte source read failed: \{err}")',
         r'''err => {
        if self.interrupted { return false }
        self.interrupted = true
        raise InvalidDialect("byte source read failed: \{err}")
      }'''),
        ("if got == 0 {", "self.interrupted = false\n    if got == 0 {"),
    ]:
        need(text.count(old) == 1, "mooncsv mutation anchor changed: " + old)
        text = text.replace(old, new)
    reader.write_bytes(text.encode())
    log = moon(work, "mutant", ["test", "csv/partial_read_wbtest.mbt", "--target", "js",
                                "--frozen", "--deny-warn", "--test-failure-json"], failure=True)
    failures = [json.loads(line) for line in log.splitlines() if line.startswith("{")]
    need("Total tests: 5, passed: 4, failed: 1." in log and len(failures) == 1
         and failures[0]["test_name"].startswith("mooncsv sweeps every partition")
         and failures[0]["message"].endswith(" FAILED: MoonProbe read=1 mode=persistent contract failed"),
         "expected only the persistent CSV error check to fail\n" + log[-900:])
    print("simulated CSV: repeated error mistaken for EOF caught at read=1 mode=persistent")


def delivery(out, sources, blocks, pair, case):
    spec = [base64.b64encode(case["data"]).decode(), case["cap"], case["anchor"],
            case["status"], case["events"]]
    template = (EXAMPLES/"delivery.mbt.in").read_text(encoding="utf8")
    template = template.replace("BOUNDARY_CASE", "(" + ", ".join(map(json.dumps, spec)) + ")")
    template = template.replace("AIRPORT_PAIR", json.dumps(base64.b64encode(pair).decode()))
    template = template.replace("AIRPORT_BLOCKS", json.dumps([base64.b64encode(b).decode() for b in blocks]))
    original = limit_report = None
    airports = {}
    results = {}
    for name in ("csv", "candidate"):
        work = out/name
        reader = moon(work, "reader", [
            "test", "csv/reader_wbtest.mbt", "--target", "js", "--frozen", "--deny-warn"])
        need("Total tests: 2, passed: 2, failed: 0." in reader,
             f"{name}: reader contract tests did not both pass")
        print(f"{name} reader contract: 2/2 passed (moonvar sources and mooncsv)")
        partial = moon(work, "partial-read", [
            "test", "csv/partial_read_wbtest.mbt", "--target", "js", "--frozen", "--deny-warn"])
        need("Total tests: 5, passed: 5, failed: 0." in partial,
             f"{name}: the short-read and fault sweep tests did not all run")
        print(f"{name} partial reads: 5/5 passed (moonvar and mooncsv, once and persistent)")
        # Same split point as integration/csv-lab/build.py. Keep the real ByteSource.
        main = work/"csv/main.mbt"
        adapter, _ = main.read_text(encoding="utf8").split("///|\nfn probe(", 1)
        driver = adapter + template.replace("FIND_BOUNDARIES", str(name == "csv").lower())
        for key, saved in (("SAVED_WITNESS", original), ("SAVED_LIMIT_WITNESS", limit_report)):
            witness = ("report.to_json().stringify()" if saved is None else
                       json.dumps(json.dumps(saved, separators=(",", ":"))))
            driver = driver.replace(key, witness)
        main.write_bytes(driver.encode())
        observed = json.loads(moon(work, "delivery", [
            "run", "csv", "--target", "js", "--release", "--frozen", "--deny-warn"]))
        report, replay = observed["report"], observed["replay"]
        expected = "FAIL" if name == "csv" else "PASS"
        need(report["status"] == replay["status"] == expected, name+" search or replay")
        if name == "csv":
            original = report
            need(base64.b64decode(report["original"]) == EXPECTED["quote"][0]
                 and report["originalCuts"] == list(range(1, 14))
                 and base64.b64decode(report["bytes"]) == EXPECTED["reduced"][0]
                 and report["cuts"] == [3], "unexpected CSV reduction")
            need(report["difference"] == dict(kind="EVENT_COUNT", event=0, control=BARE,
                 observed=BARE, expectedItem=None, actualItem=A), "wrong missing row")
            write_json(out/"witness.json", original)
            print(f"quote: {len(EXPECTED['quote'][0])} bytes cuts={report['originalCuts']} -> "
                  f"{len(EXPECTED['reduced'][0])} bytes {base64.b64decode(report['bytes']).hex(' ')} "
                  f"cuts={report['cuts']} {report['difference']['kind']} event={report['difference']['event']}")
        for field in ("original", "reduced"):
            need(replay[field] == (original["difference"] if name == "csv" else None),
                 name+" changed replay "+field)
        limit_result = verify_limit(observed["fieldLimit"], pair, limit_report)
        if name == "csv":
            limit_report = limit_result
            write_json(out/"airport-witness.json", limit_result)
            generated, count = export_boundary(out, case, observed["boundaries"])
            test_count = 5 + count
        native = native_delivery(out/("native-"+name), sources, name, generated, test_count)
        print(f"{name} airports: {len(pair)} bytes, {len(limit_report['originalCuts'])} "
              f"cuts -> {limit_report['cuts']}, replay={observed['fieldLimit']['replay']['status']}")
        airports[name] = compare_airports(observed["airports"], blocks, name == "csv")
        cases = observed["cases"]
        table = compare_delivery(cases, name == "csv")
        full = cases[2]["whole"]["groups"][0]["events"]
        need(observed["at3"] == [A] and full == ([] if name == "csv" else [A]),
             name+" reduced read disagrees with native test")
        print(f"{name} expected={first_column(EXPECTED['reduced'][2])} whole={first_column(full)} "
              f"cut[3]={first_column(observed['at3'])} terminal={cases[2]['whole']['groups'][0]['status']}")
        for method, row in table.items():
            print(f"  {method}: calls={row['calls']} status-only=0 "
                  f"missing={row['missedReads']} cases={row['affected']} "
                  f"signatures={len(row['signatures'])} ms={row['ms']}")
        results[name] = dict(native=native, replay=replay["status"], comparison=table,
                             searchCalls=observed["searchCalls"], searchMs=observed["searchMs"],
                             checked=report["checked"], attempts=report["attempts"],
                             cuts=[len(report["originalCuts"]), len(report["cuts"])])
        print(f"{name} native exit={native['exit']} passed={native['passed']}/{test_count} "
              f"replay={replay['status']}", flush=True)
    pins = {key: pin for key, pin in PINS.items() if key != "jsonl"}
    write_json(out/"airports.json", dict(readers=airports, seed=20261213, blockRows=8,
                                         blocks=len(blocks), sha256=AIRPORT_SHA))
    write_json(out/"delivery.json", dict(readers=results, sourcePins=pins, status="PASS",
                                        cases=list(DELIVERY_CASES), seed=20261213))


def run(args, *, focused=False):
    if focused:
        cap = args.field_limit if args.field_limit is not None else 32
        inputs = delivery_inputs(args.boundary_csv, cap)
    out = args.out.resolve()
    cache = args.cache.resolve()
    out.mkdir(parents=True, exist_ok=False)
    cache.mkdir(parents=True, exist_ok=True)
    temp = out / "tmp"
    temp.mkdir()
    os.environ.update(TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp),
                      NODE_COMPILE_CACHE=str(temp / "node"), GIT_TERMINAL_PROMPT="0",
                      GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                      GIT_ALLOW_PROTOCOL="file" if args.offline else "https")
    if args.offline:
        need(args.archive, "supply --archive for a fully offline replay")
    if args.archive:
        archive = args.archive.resolve()
    else:
        packages = out / "package"
        moon(ROOT, "pack", ["package", "--list", "--target-dir", str(packages)], log_dir=out)
        archive, = (packages / "publish").glob("*.zip")
    sources = out / "sources"
    sources.mkdir()
    install_probe(sources / "probe", archive)
    for name in PINS:
        if focused and name == "jsonl":
            continue
        checkout(name, sources / name, cache, args.offline)

    for name in ("csv", "candidate"):
        mods = {key: sources / key for key in ("probe", "moonknob", "moonvar")}
        mods["mooncsv"] = sources / name
        workspace(out / name, mods, ["csv"])
    if focused:
        delivery(out, sources, *inputs)
        check_segment_offset(out/"segment-offset", sources)
        check_repeated_error(out/"repeated-error", sources)
        return
    for name in ("jsonl", "simulated"):
        workspace(out / name, {"probe": sources / "probe", "scanner": sources / "jsonl"},
                  ["single", "jsonl"])

    # A controlled regression: a CR in a one-byte feed is wrongly counted
    # against a full line's length. Neither upstream file nor cached tree changes.
    mutant = out / "simulated/scanner/scanner.mbt"
    before = mutant.read_bytes()
    old = b"length == self.max_line_bytes && byte == b'\\r'"
    need(before.count(old) == 1, "mutation anchor changed")
    after = before.replace(old, old + b" && chunk.length() > 1")
    mutant.write_bytes(after)
    targets = {}
    for target in args.target:
        result = {}
        for name in ("csv", "candidate"):
            text = moon(out / name, target, ["run", "csv", "--target", target, "--frozen", "--deny-warn"])
            result[name] = check_csv(text, name == "candidate")
        for name in ("jsonl", "simulated"):
            result[name] = check_jsonl(out / name, target, name == "simulated")
        if targets:
            need(result == next(iter(targets.values())), "backend disagreement: " + target)
        targets[target] = result
        print(target, "PASS: CSV baseline and candidate, JSONL and its negative control", flush=True)
    report = dict(status="PASS", archiveSHA256=sha(archive.read_bytes()),
                  sourcePins=PINS, mutatedScanner=dict(original=sha(before), simulated=sha(after)),
                  targets=targets)
    write_json(out / "summary.json", report)
    print("Wrote", out / "summary.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="fresh directory for logs and workspaces")
    parser.add_argument("--cache", type=Path, default=ROOT / "work/downstream-cache")
    parser.add_argument("--archive", type=Path, help="use an existing MoonProbe package ZIP")
    parser.add_argument("--delivery", action="store_true",
                        help="small CSV delivery regression and native replay (JS)")
    parser.add_argument("--boundary-csv", type=Path, help="two headerless UTF-8 records for --delivery export")
    parser.add_argument("--field-limit", type=int, help="field byte cap for --delivery export (default 32)")
    parser.add_argument("--offline", action="store_true", help="only read pinned Git objects from cache")
    parser.add_argument("--target", nargs="+", choices=["js", "wasm", "wasm-gc", "native"], default=["js"])
    try:
        args = parser.parse_args()
        if not args.delivery and (args.boundary_csv or args.field_limit is not None):
            parser.error("--boundary-csv and --field-limit require --delivery")
        if args.delivery and args.target != ["js"]:
            parser.error("--delivery uses the JS reader")
        run(args, focused=args.delivery)
    except (OSError, subprocess.SubprocessError, ValueError, csv.Error, zipfile.BadZipFile) as exc:
        sys.exit("Downstream verification failed: " + str(exc))
