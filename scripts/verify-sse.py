"""Verify SSE events and reconnect state over byte partitions and independent EOFs."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
from moonprobe_env import use_sdk

CACHE = ROOT / "work" / "stream-cache" / "mttp.git"
REMOTE = "https://github.com/gaato/mttp.git"
COMMIT = "3673702af9b49f9620257ce3f5a31cfe0e2845ac"
TREE = "5d0520c1795da642cffd3536cf2e55a8f0d9e414"
OBJECTS = {
    "mttp_core": "8c4b63fdc0bb658b7bfadba39c38425e41ceddbe",
    "mttp_core/src/sse": "72cb895e382cd699b62ac1b4f2bede09c39956a6",
    "conformance": "1ac562a2a39cbf880eb6c2f9f2b50d1e4a8a07d5",
    "conformance/src/sse": "8796efef7bfb3aaea562d458d1b5896d8b09a56c",
}
CORPUS = "a1c6e2dc152ec9f4f1cd14013496165bbc5524ee49ef85d839bddbf28f397553"
EXPECTED = {"status": "PASS", "cases": 10, "checked": 14335, "endpoints": 247,
            "prefixes": 2560, "allPairs": 10}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def reference(raw):
    """Rebuild a complete prefix from scratch. No upstream parser or shared state."""
    events = []
    pending = committed = hint = delay = None
    kind, body = "", []
    # The fixtures include incomplete scalars and an invalid sequence. Consume
    # only CR-, LF- or CRLF-terminated lines and at most one initial BOM.
    text = raw.decode("utf-8-sig", errors="replace")
    for line in re.findall(r"([^\r\n]*)(?:\r\n|\r|\n)", text):
        if not line:
            committed = pending
            if body:
                events.append([kind or "message", "\n".join(body), committed, hint])
                hint = None
            kind, body = "", []
            continue
        field, _, value = line.partition(":")
        value = value.removeprefix(" ")
        if field == "id" and "\x00" not in value:
            pending = value
        elif field == "event":
            kind = value
        elif field == "data":
            body.append(value)
        elif field == "retry" and re.fullmatch("[0-9]+", value):
            # Per-event hints, optional IDs and the hour cap belong to mttp_core.
            hint = delay = min(int(value), 3_600_000)
    return [events, [committed, delay]]


def check_traces(out, target, traces):
    entries = [[row["name"], row["input"]] for row in traces]
    digest = hashlib.sha256(json.dumps(entries).encode("ascii")).hexdigest()
    require(digest == CORPUS and len(entries) == 13, "SSE fixture bytes or order changed")
    oracle = {}
    for name, encoded in entries:
        data = base64.b64decode(encoded, validate=True)
        oracle[name] = [reference(data[:i]) for i in range(len(data) + 1)]
    save(out / (target + "-reference.json"), oracle)
    snapshots = {}
    for mode in ("whole", "bytewise"):
        actual = {row["name"]: row[mode] for row in traces}
        save(out / (target + "-" + mode + ".json"), actual)
        for name, expected in oracle.items():
            rows = actual[name]
            require(len(rows) == len(expected), f"{target} {name} {mode} missing endpoints")
            for stop, (want, got) in enumerate(zip(expected, rows)):
                require(json.dumps(got) == json.dumps(want),
                        f"{target} {name} {mode} prefix {stop} expected {want!r}, got {got!r}")
        snapshots[mode] = sum(map(len, actual.values()))
        require(snapshots[mode] == 409, f"unexpected {mode} snapshot count")
    return {"cases": len(entries), "sha256": digest, **snapshots}


def upstream(run, source, offline, lab):
    git = ("git", "-C", CACHE)
    if source:
        require(offline and source.is_dir(), "--source needs --offline and a local Git repository")
        require(run("source", "git", "-C", source, "rev-parse", "--verify",
                    COMMIT + "^{tree}") == TREE, "local mttp revision mismatch")
    if not CACHE.exists():
        require(not offline or source, "missing mttp cache, use --offline --source <repo>")
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        run("init", "git", "init", "--bare", CACHE)
    require(run("bare", *git, "rev-parse", "--is-bare-repository") == "true",
            "expected a bare mttp cache")
    if not run("cached", *git, "rev-parse", "--verify", "--quiet",
               COMMIT + "^{commit}", accept=(0, 1)):
        require(not offline or source, "mttp revision missing from offline cache")
        run("fetch", *git, "-c", "credential.helper=", "-c", "http.extraHeader=",
            "fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", "--update-shallow",
            source or REMOTE, COMMIT + ":refs/heads/pinned")
    require(run("tree", *git, "rev-parse", "--verify", COMMIT + "^{tree}") == TREE,
            "unexpected mttp tree")
    for path, sha in OBJECTS.items():
        require(run(path.replace("/", "-"), *git, "rev-parse", "--verify",
                    TREE + ":" + path) == sha, "unexpected subtree " + path)
    archive = run("export", *git, "archive", "--format=zip", TREE, "--",
                  "LICENSE", "mttp_core/moon.mod", "mttp_core/README.md", "mttp_core/src",
                  "mttp_core/LICENSE", "mttp_core/NOTICE",
                  "conformance/moon.mod", "conformance/NOTICE", "conformance/src/harness",
                  "conformance/src/sse", binary=True)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for entry in z.infolist():
            if entry.is_dir():
                continue
            path = lab / entry.filename
            require(path.resolve().is_relative_to(lab), "unexpected archive path")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(z.read(entry))



def verify(out, args):
    use_sdk(ROOT)
    lab = out / "workspace"
    temp = out / "tmp"
    lab.mkdir()
    temp.mkdir()
    env = dict(os.environ, TEMP=str(temp), TMPDIR=str(temp), TMP=str(temp),
               NODE_COMPILE_CACHE=str(temp / "node"), XDG_CACHE_HOME=str(temp / "cache"))
    git_env = {k: v for k, v in env.items() if not k.startswith(("GIT_", "SSH_"))}
    git_env.update(GIT_ALLOW_PROTOCOL="file" if args.offline else "https",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                   HOME=str(temp), USERPROFILE=str(temp), GIT_OPTIONAL_LOCKS="0",
                   GIT_TERMINAL_PROMPT="0")

    def run(label, *cmd, binary=False, accept=(0,)):
        p = subprocess.run(cmd, cwd=lab, env=git_env if cmd[0] == "git" else env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=240)
        (out / (label + ".stderr")).write_bytes(p.stderr)
        (out / (label + ".exit")).write_text(str(p.returncode) + "\n", encoding="utf-8")
        if not binary:
            (out / (label + ".stdout")).write_bytes(p.stdout)
        require(p.returncode in accept, f"{label} exited {p.returncode}, inspect {label}.stderr")
        return p.stdout if binary else p.stdout.decode("utf-8").strip()

    lock = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    versions = run("toolchain", "moon", "version", "--all")
    for name in ("moon", "moonc"):
        require(name + " " + lock[name] in versions, name + " version mismatch")
    node = run("node", "node", "-v")
    require(node == "v24.20.0", "expected Node 24.20.0")
    upstream(run, args.source.resolve() if args.source else None, args.offline, lab)
    for package in ("engine", "stream"):
        shutil.copytree(ROOT / package, lab / "probe" / package)
    shutil.copyfile(ROOT / "moon.mod", lab / "probe" / "moon.mod")
    dest = lab / "consumer"
    dest.mkdir()
    for name in ("moon.mod", "moon.pkg", "main.mbt", "snapshots.mbt", "observe.mbt"):
        shutil.copyfile(ROOT / "integration" / "sse" / name, dest / name)
    (lab / "moon.work").write_text(
        'members = ["./probe","./consumer","./mttp_core","./conformance"]\n', encoding="utf-8")
    save(out / "inputs.json", {p.relative_to(lab).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted(lab.rglob("*")) if p.is_file()})
    run("format", "moon", "fmt", "consumer", "--check")
    results = {}
    for target in ("js", "wasm-gc"):
        flags = ("--target", target, "--frozen")
        tests = run("upstream-" + target, "moon", "test", "conformance/src/sse", *flags)
        require(tests == "Total tests: 6, passed: 6, failed: 0.",
                "unexpected upstream SSE test count on " + target)
        result = json.loads(run(target, "moon", "run", "consumer", *flags))
        require({k: result[k] for k in EXPECTED} == EXPECTED, "unexpected totals on " + target)
        traces = result.pop("traces")
        result["reference"] = check_traces(out, target, traces)
        require(len(result["rows"]) == 10, "missing SSE results")
        for row, trace in zip(result["rows"], traces):
            n = len(trace["whole"]) - 1
            require(row == {"name": trace["name"], "bytes": n, "checked": min(1536, 2**(n-1)-1),
                            "allPairs": True, "prefixes": 256, "endpoints": n - 1},
                    "incomplete partition coverage on " + trace["name"])
        results[target] = result
    require(results["js"] == results["wasm-gc"], "cross-target disagreement")
    save(out / "cases.json", results["js"].pop("rows"))
    return {**results["js"], "consumer": "gaato/mttp_core@0.3.3", "seed": 20261213,
            "upstreamTests": 6, "upstreamCommit": COMMIT, "upstreamTree": TREE,
            "subtrees": OBJECTS, "targets": list(results), "moon": lock["moon"],
            "moonc": lock["moonc"], "node": node}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="fresh output directory")
    parser.add_argument("--offline", action="store_true", help="only use local Git objects")
    parser.add_argument("--source", type=Path, help="seed cache from a local mttp repo, requires --offline")
    args = parser.parse_args()
    out = args.out.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}))
        return 1
    try:
        result = verify(out, args)
    except (KeyError, OSError, RuntimeError, SystemExit, TypeError, ValueError,
            subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        result = {"status": "FAIL", "error": str(exc)}
    save(out / "summary.json", result)
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
