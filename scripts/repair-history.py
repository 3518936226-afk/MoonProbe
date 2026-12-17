"""Replay one upstream RepairStream checkpoint regression across three Git trees."""
import argparse
import base64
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

REPO = ROOT / "work" / "stream-cache" / "repair-history.git"
REMOTE = "https://github.com/ZSY2221/moon_json_repair.git"
PINS = {
    "before": ("588bff8468f8f8d57a25f949719940a42b0f52ff", "bd68ddcb4e478fa5d39395e2b3a3f71669c9d695", "0.3.0"),
    "fixed": ("4e121f8a6c8e22e1ec332841b37c75dec9a6c107", "bf1f064b5fe84ab1c5763d35bb1a0409fd071000", "0.3.0"),
    "current": ("d86e9b197ee3da89a16e0fbb3afd8b386c1ffee4", "700c604c275cb9ef7d36bcdcfa15012db794d07a", "0.5.0"),
}
TARGETS = ["js", "wasm-gc"]
PAYLOAD = "{\"\":\"'\"}"
FIXTURE = ("<think><think>\"\n</think>\n'\n</think>\n" + PAYLOAD + "\n").encode("ascii")
DIFF = {"kind": "CODE", "event": -1, "control": "ok", "observed": "MISSED_CHECKPOINT",
        "expectedItem": None, "actualItem": None}
ENV_KEY = "MOONPROBE_HISTORY_WITNESS"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def prepare_cache(run, source, offline):
    git = ("git", "-C", REPO)
    if source:
        require(source.is_dir(), "expected a local Git repository")
        for label, (commit, tree, _) in PINS.items():
            require(run(label + "-source", "git", "-C", source, "rev-parse", "--verify",
                        commit + "^{tree}") == tree, "unmatched local tree for " + label)
    if not REPO.exists():
        require(not offline or source, "missing offline repair-history.git")
        REPO.parent.mkdir(parents=True, exist_ok=True)
        run("init", "git", "init", "--bare", REPO)
    require(run("bare", *git, "rev-parse", "--is-bare-repository") == "true",
            "expected a bare repair-history cache")
    missing = []
    for label, (commit, _, _) in PINS.items():
        if not run(label + "-cached", *git, "rev-parse", "--verify", "--quiet",
                   commit + "^{commit}", accept=(0, 1)):
            missing.append(commit + ":refs/heads/" + label)
    if missing:
        require(not offline or source, "missing cached history revision")
        run("fetch", *git, "-c", "credential.helper=", "fetch", "--no-tags", "--depth=1",
            "--no-recurse-submodules", source or REMOTE, *missing)
    for label, (commit, tree, _) in PINS.items():
        require(run(label + "-tree", *git, "rev-parse", "--verify", commit + "^{tree}") == tree,
                "unexpected upstream tree for " + label)


def workspace(lab, tree, version, env):
    (lab / "upstream").mkdir(parents=True)
    # Only the root library is built. The upstream checkout, SDK and tools never run.
    archive = subprocess.check_output(("git", "-C", REPO, "archive", "--format=zip", tree),
                                      cwd=lab, env=env, timeout=60, stderr=subprocess.PIPE)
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
    consumer = lab / "consumer"
    consumer.mkdir()
    src = ROOT / "integration" / "repair-history"
    for name in ("moon.pkg", "main.mbt", "README.md"):
        shutil.copyfile(src / name, consumer / name)
    module = (src / "moon.mod").read_text(encoding="utf-8")
    require(module.count("ZSY2221/json_repair@0.5.0") == 1, "unexpected consumer manifest")
    (consumer / "moon.mod").write_text(module.replace("ZSY2221/json_repair@0.5.0",
                                      "ZSY2221/json_repair@" + version), encoding="utf-8")
    (lab / "moon.work").write_text('members = ["./probe", "./upstream", "./consumer"]\n',
                                   encoding="utf-8")
    save(lab / "inputs.json", {p.relative_to(lab).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted(lab.rglob("*")) if p.is_file()})


def validate(report, label):
    old = label == "before"
    status = "FAIL" if old else "PASS"
    hit = DIFF if old else None
    check = report["check"]
    fixture = base64.b64encode(FIXTURE).decode("ascii")
    require(report["bytes"] == len(FIXTURE) and report["final"] == PAYLOAD,
            label + " terminal mismatch")
    require(report["stable"] is (not old) and report["offset"] == (0 if old else 44)
            and report["singletonHits"] == ([44] if old else []), label + " checkpoint mismatch")
    require(check["status"] == status and check["checked"] == (1 if old else 128)
            and check["original"] == check["bytes"] == fixture and check["seed"] == 20261213
            and check["originalCuts"] == (list(range(1, 45)) if old else [])
            and check["cuts"] == ([44] if old else []) and check["difference"] == hit,
            label + " unexpected search result")
    require(report["verification"] == {"status": status, "expected": DIFF,
            "original": hit, "reduced": hit}, label + " witness replay mismatch")


def verify(out, source, offline):
    temp = out / "tmp"
    temp.mkdir()
    env = dict(os.environ, TMP=str(temp), TMPDIR=str(temp), TEMP=str(temp),
               NODE_COMPILE_CACHE=str(temp / "node"), GIT_TERMINAL_PROMPT="0",
               GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1")
    env.pop(ENV_KEY, None)
    if offline:
        env["GIT_ALLOW_PROTOCOL"] = "file"

    def run(label, *args, cwd=out, accept=(0,)):
        p = subprocess.run(args, cwd=cwd, env=env, capture_output=True, timeout=180)
        (out / (label + ".stdout")).write_bytes(p.stdout)
        (out / (label + ".stderr")).write_bytes(p.stderr)
        (out / (label + ".exit")).write_text(str(p.returncode) + "\n", encoding="utf-8")
        require(p.returncode in accept, f"{label} exited {p.returncode}, inspect {label}.stderr")
        return p.stdout.decode("utf-8").strip()

    pin = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    versions = run("toolchain", "moon", "version", "--all")
    for tool in ("moon", "moonc"):
        require(tool + " " + pin[tool] in versions, tool + " version mismatch")
    node = run("node", "node", "-v")
    require(node == "v24.20.0", "expected Node 24.20.0")
    prepare_cache(run, source, offline)
    reports = {}
    for label, (_, tree, version) in PINS.items():
        lab = out / label
        workspace(lab, tree, version, env)
        run(label + "-format", "moon", "fmt", "--check", "consumer", cwd=lab)
        for target in TARGETS:
            step = label + "-" + target
            report = json.loads(run(step, "moon", "run", "consumer", "--target", target, cwd=lab))
            validate(report, label)
            require(reports.setdefault(label, report) == report, step + " differs across targets")
        if label == "before":
            # Both old targets produced the same report. Send this saved witness
            # to each later consumer, without recompiling any upstream source changes.
            witness = out / "witness.json"
            save(witness, report["check"])
            env[ENV_KEY] = witness.read_text(encoding="utf-8")

    return {
        "status": "PASS", "cases": 1, "cut": 44, "targets": TARGETS, "seed": 20261213,
        "checked": sum(r["check"]["checked"] for r in reports.values()),
        **{k: v["check"]["status"] for k, v in reports.items()},
        "replay": {k: v["verification"]["status"] for k, v in reports.items()},
        "offsets": {k: v["offset"] for k, v in reports.items()},
        "final": PAYLOAD, "moon": pin["moon"], "moonc": pin["moonc"], "node": node,
        "pins": {k: {"commit": c, "tree": t, "version": v} for k, (c, t, v) in PINS.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--offline", action="store_true", help="no remote Git fetch")
    parser.add_argument("--source", type=Path, help="local Git mirror with all three commits")
    args = parser.parse_args()
    out = args.out.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}))
        return 1
    try:
        summary = verify(out, args.source.resolve() if args.source else None, args.offline)
    except (KeyError, OSError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError,
            zipfile.BadZipFile) as exc:
        summary = {"status": "FAIL", "error": str(exc)}
    save(out / "summary.json", summary)
    print(json.dumps(summary, separators=(",", ":")))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    use_sdk(ROOT)
    sys.exit(main())
