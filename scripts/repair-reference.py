"""Check a historical RepairStream regression that chunk equivalence alone misses."""
import argparse
import base64
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
history = importlib.import_module("repair-history")
require, save = history.require, history.save
KEY = "MOONPROBE_REFERENCE_WITNESS"
DRAFTS = b"<think><think>{\"draft\":\"unfinished\n</think>\n{'next':'\n</think>\n"
INPUT = DRAFTS + b"{\"answer\":\"'body\"}"
REDUCED = DRAFTS + b"{\"\":\"'\"}"
DIFF = {"kind": "CODE", "event": -1, "control": "STABLE", "observed": "PENDING",
        "expectedItem": None, "actualItem": None}


def workspace(lab, tree, version, env):
    # Reuse the validated library-only extraction and versioned workspace.
    history.workspace(lab, tree, version, env)
    src, dest = ROOT / "integration" / "repair-reference", lab / "consumer"
    for name in ("main.mbt", "moon.pkg", "README.md"):
        shutil.copyfile(src / name, dest / name)
    module = (src / "moon.mod").read_text(encoding="utf-8")
    require(module.count("ZSY2221/json_repair@0.5.0") == 1, "unexpected consumer dependency")
    (dest / "moon.mod").write_text(module.replace("ZSY2221/json_repair@0.5.0",
                                                 "ZSY2221/json_repair@" + version), encoding="utf-8")
    save(lab / "inputs.json", {p.relative_to(lab).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in sorted(lab.rglob("*")) if p.is_file() and p != lab / "inputs.json"})


def validate(report, label):
    old = label == "before"
    status, hit = ("FAIL", DIFF) if old else ("PASS", None)
    data, small = (base64.b64encode(s).decode("ascii") for s in (INPUT, REDUCED))
    check, ref = report["check"], report["comparison"]
    dense = list(range(1, len(INPUT)))
    require(check["format"] == 1 and check["status"] == "PASS" and check["difference"] is None
            and check["original"] == check["bytes"] == data and check["checked"] == 128
            and check["seed"] == 20261213 and check["singles"] == len(dense)
            and check["pairwiseComplete"] is True and check["exhaustive"] is False,
            label + ": unexpected partition search")
    require(ref["format"] == 2 and ref["reference"] == "overlapping-drafts/1"
            and ref["status"] == status and ref["difference"] == hit
            and ref["original"] == data and ref["originalCuts"] == dense
            and ref["bytes"] == (small if old else data) and ref["cuts"] == ([] if old else dense)
            and (0 < ref["attempts"] <= 4096 if old else ref["attempts"] == 0)
            and ref["budgetHit"] is False, label + ": unexpected reference comparison")
    require(report["verification"] == {"status": status, "expected": DIFF,
                                       "original": hit, "reduced": hit},
            label + ": original or reduced replay mismatch")
    require(report["checkpoints"] == [
        {"bytes": n, "expected": "STABLE", "expectedOffset": str(n),
         "whole": "PENDING" if old else "STABLE", "offset": "0" if old else str(n),
         "singleCuts": n - 1, "doubleCuts": (n - 1) * (n - 2) // 2}
        for n in (len(INPUT), len(REDUCED))], label + ": wrong whole-input checkpoints or cut counts")


def verify(out, offline, source):
    temp = out / "tmp"
    temp.mkdir()
    env = dict(os.environ, TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
               NODE_COMPILE_CACHE=str(temp / "node"), GIT_TERMINAL_PROMPT="0",
               GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1")
    env.pop(KEY, None)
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
    history.prepare_cache(run, source, offline)
    reports = {}
    for label, (_, tree, version) in history.PINS.items():
        lab = out / label
        workspace(lab, tree, version, env)
        run(label + "-format", "moon", "fmt", "--check", "consumer", cwd=lab)
        for target in history.TARGETS:
            step = label + "-" + target
            report = json.loads(run(step, "moon", "run", "consumer", "--target", target,
                                    "--frozen", cwd=lab))
            validate(report, label)
            require(reports.setdefault(label, report) == report, step + " differs across targets")
        if label == "before":
            witness = out / "witness.json"
            save(witness, report["comparison"])
            env[KEY] = witness.read_text(encoding="utf-8")

    return {
        "status": "PASS", "targets": history.TARGETS, "seed": 20261213,
        "bytes": [len(INPUT), len(REDUCED)], "cuts": [len(INPUT) - 1, 0],
        "attempts": reports["before"]["comparison"]["attempts"],
        "partition": {k: v["check"]["status"] for k, v in reports.items()},
        "reference": {k: v["comparison"]["status"] for k, v in reports.items()},
        "replay": {k: v["verification"]["status"] for k, v in reports.items()},
        "checkpoints": {k: v["checkpoints"] for k, v in reports.items()},
        "moon": pin["moon"], "moonc": pin["moonc"], "node": node,
        "pins": {k: {"commit": c, "tree": t, "version": v} for k, (c, t, v) in history.PINS.items()},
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
        summary = verify(out, args.offline, args.source.resolve() if args.source else None)
    except (KeyError, OSError, RuntimeError, TypeError, ValueError, subprocess.SubprocessError,
            zipfile.BadZipFile) as exc:
        summary = {"status": "FAIL", "error": str(exc)}
    save(out / "summary.json", summary)
    print(json.dumps(summary, separators=(",", ":")))
    return 0 if summary["status"] == "PASS" else 1


if __name__ == "__main__":
    history.use_sdk(ROOT)
    sys.exit(main())
