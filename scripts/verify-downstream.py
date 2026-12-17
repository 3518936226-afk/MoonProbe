"""Run MoonProbe on small, pinned third-party fixtures. Python 3.11+, Git, moon.

The upstream source stays untouched. All generated files are under --out or
--cache. Only the JSONL negative control edits a disposable scanner copy.
A passing run is local compatibility evidence, not an endorsement.
"""

import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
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


def run(args):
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
        checkout(name, sources / name, cache, args.offline)

    for name in ("csv", "candidate"):
        mods = {key: sources / key for key in ("probe", "moonknob", "moonvar")}
        mods["mooncsv"] = sources / name
        workspace(out / name, mods, ["csv"])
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
    parser.add_argument("--offline", action="store_true", help="only read pinned Git objects from cache")
    parser.add_argument("--target", nargs="+", choices=["js", "wasm", "wasm-gc", "native"], default=["js"])
    try:
        run(parser.parse_args())
    except (OSError, subprocess.SubprocessError, ValueError, zipfile.BadZipFile) as exc:
        sys.exit("Downstream verification failed: " + str(exc))
