"""Rebuild the standalone RepairStream consumer from pinned upstream sources."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
# Embedded Python may omit the entry script's own directory from sys.path.
sys.path.insert(0, str(ROOT/"scripts"))
from moonprobe_env import use_sdk

CACHE = ROOT / "work" / "stream-cache"
REPO = CACHE / "json_repair.git"
REMOTE = "https://github.com/ZSY2221/moon_json_repair.git"
PIN = "d86e9b197ee3da89a16e0fbb3afd8b386c1ffee4"
TREE = "700c604c275cb9ef7d36bcdcfa15012db794d07a"
EXPECTED = {
    "consumer": "ZSY2221/json_repair@0.5.0", "seed": 20261213, "cases": 10,
    "checked": 583, "repaired": 4, "rejected": 2, "frames": 226,
    "refusals": 11, "recoveries": 3,
    "injected": {"cuts": [2], "fault": "snapshot"}, "status": "PASS",
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def prepare(out, source, offline):
    lab = out / "workspace"
    (lab / "probe").mkdir(parents=True)
    (lab / "upstream").mkdir()
    (lab / "consumer").mkdir()
    temp = out / "tmp"
    temp.mkdir()
    CACHE.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, TMP=str(temp), TMPDIR=str(temp), TEMP=str(temp),
               NODE_COMPILE_CACHE=str(CACHE / "node"), GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")

    def run(label, *command):
        p = subprocess.run(command, capture_output=True, cwd=lab, env=env, timeout=180)
        (out / (label + ".stdout")).write_bytes(p.stdout)
        (out / (label + ".stderr")).write_bytes(p.stderr)
        (out / (label + ".exit")).write_text(str(p.returncode) + "\n", encoding="utf-8")
        require(p.returncode == 0, f"{label} exited {p.returncode}, inspect {label}.stderr")
        return p.stdout.decode("utf-8").strip()

    git = ("git", "-C", REPO)
    if source:
        require(source.is_dir(), "--source must be a local Git directory")
        require(run("source", "git", "-C", source, "rev-parse", "--verify",
                    PIN + "^{tree}") == TREE, "unexpected local source tree")
    if not REPO.exists():
        require(not offline or source, "missing pinned json_repair cache")
        run("init", "git", "init", "--bare", REPO)
    require(run("bare", *git, "rev-parse", "--is-bare-repository") == "true",
            "unexpected json_repair cache type")
    if subprocess.run((*git, "cat-file", "-e", PIN + "^{commit}"), env=env,
                      cwd=lab, capture_output=True, timeout=30).returncode:
        require(not offline or source, "missing cached json_repair revision")
        run("fetch", *git, "-c", "credential.helper=", "fetch", "--depth=1",
            "--no-tags", "--no-recurse-submodules", source or REMOTE,
            PIN + ":refs/heads/pinned")
    require(run("tree", *git, "rev-parse", "--verify", PIN + "^{tree}") == TREE,
            "unexpected json_repair tree")
    # Export only the root library and provenance files, with no hooks,
    # adapters, demos, upstream tests or uncommitted checkout changes.
    archive = subprocess.check_output((*git, "archive", "--format=zip", TREE),
                                      cwd=lab, env=env, timeout=60)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for name in z.namelist():
            if Path(name).name != name:
                continue
            library = name.endswith(".mbt") and not name.endswith(("_test.mbt", "_wbtest.mbt"))
            if library or name in {"moon.pkg", "moon.mod", "LICENSE", "README.md"}:
                (lab / "upstream" / name).write_bytes(z.read(name))
    for package in ("engine", "stream"):
        shutil.copytree(ROOT / package, lab / "probe" / package)
    shutil.copyfile(ROOT / "moon.mod", lab / "probe" / "moon.mod")
    for name in ("moon.mod", "moon.pkg", "main.mbt", "README.md"):
        shutil.copyfile(ROOT / "integration" / "repair" / name, lab / "consumer" / name)
    (lab / "moon.work").write_text('members = ["./probe", "./upstream", "./consumer"]\n',
                                   encoding="utf-8")
    hashes = {path.relative_to(lab).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
              for path in sorted(lab.rglob("*")) if path.is_file()}
    (out / "inputs.json").write_text(json.dumps(hashes, indent=2) + "\n", encoding="utf-8")
    return run


def verify(out, source, offline):
    run = prepare(out, source, offline)
    pin = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    versions = run("toolchain", "moon", "version", "--all")
    for name in ("moon", "moonc"):
        require(name + " " + pin[name] in versions, name + " version mismatch")
    node = run("node", "node", "-v")
    require(node == "v24.20.0", "expected Node 24.20.0")
    run("format", "moon", "fmt", "--check", "consumer")
    reports = {}
    for target in ("wasm-gc", "js"):
        report = json.loads(run(target, "moon", "run", "consumer", "--target", target))
        require(report == EXPECTED, "unexpected consumer report for " + target)
        reports[target] = report
    return {**reports["wasm-gc"], "upstreamCommit": PIN, "upstreamTree": TREE,
            "targets": list(reports), "moon": pin["moon"], "moonc": pin["moonc"], "node": node}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--offline", action="store_true", help="no remote Git fetch")
    parser.add_argument("--source", type=Path, help="local Git mirror with pinned revision")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    try:
        summary = verify(out, args.source.resolve() if args.source else None, args.offline)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        summary = {"status": "FAIL", "error": str(exc)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, separators=(",", ":")))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    use_sdk(ROOT)
    sys.exit(main())
