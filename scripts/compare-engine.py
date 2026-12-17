"""Compare the pinned pre-fix engine with the current one in independent builds."""

import argparse
import sys
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
# Embedded Python may omit the entry script's own directory from sys.path.
sys.path.insert(0, str(ROOT/"scripts"))
from moonprobe_env import use_sdk

BASE = "95a6278db6f183f161b6f74abe176eb7f0c18650"
BASE_DIGEST = "cc8d0f33e6948c38cc5ccbb891cf1b8ea003d8998881d9032a58e16ec6873035"
FIXTURE_DIGEST = "29080bc13b0d7b9f45ae89caa9cc832fe3076c9a044bdd3ee4ad49610b3bb957"
EXPECTED = {
    "checksum": 47220,
    "corpus_len": 11,
    "report_hash": "8c2aa77b1b1a637ee02250cc0d1f5003615418f75cec8ec5e028e6402a54676b",
    "replay_hash": "f5a297382fa981bde88c0779a9ce734c7a66f4a9ff32d761cf908145bed7f718",
}
ORDER = ("baseline", "fixed", "fixed", "baseline")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def source_digest(files):
    manifest = {name: sha(data.replace(b"\r\n", b"\n")) for name, data in files.items()}
    return sha(json.dumps(manifest, sort_keys=True).encode())


def local_source(root):
    engine = root / "engine"
    inputs = [root / "moon.mod", engine / "moon.pkg", engine / "pkg.generated.mbti"]
    return {p.relative_to(root).as_posix(): p.read_bytes()
            for p in [*inputs, *engine.glob("*.mbt")]}


def pinned_source():
    cmd = ["git", "--no-optional-locks", "archive", "--format=tar", BASE,
           "--", "engine", "moon.mod"]
    result = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, timeout=60)
    if result.returncode:
        raise SystemExit("Missing pinned Git history. Supply --baseline-dir from " + BASE)
    with tarfile.open(fileobj=io.BytesIO(result.stdout), mode="r:") as archive:
        return {e.name: archive.extractfile(e).read() for e in archive if e.isfile()}


def build(directory, files, probe):
    for name, data in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    app = directory / "probe"
    app.mkdir()
    (app / "main.mbt").write_text(probe, encoding="utf-8")
    (app / "moon.pkg").write_text(
        'import { "3518936226-afk/moonprobe/engine" @engine, }\n'
        'pkgtype(kind: "executable")\n', encoding="utf-8")
    subprocess.run(["moon", "build", "probe", "--target", "js", "--release",
                    "--deny-warn"], check=True, cwd=directory, timeout=180)
    return directory / "_build/js/release/build/probe/probe.js"


def measurements(root):
    for index, label in enumerate(ORDER, 1):
        yield label, root / f"timing-{index}-{label}.json"


def summarize(root):
    rows = {"baseline": [], "fixed": []}
    for label, path in measurements(root):
        run = json.loads(path.read_text(encoding="utf-8-sig"))
        for key, expected in EXPECTED.items():
            if run.get(key) != expected:
                raise SystemExit(f"{path.name}: {key} mismatch, inspect output before comparing times")
        if len(run["samples"]) != 7:
            raise SystemExit(f"{path.name}: expected seven rounds")
        rows[label].extend(run["samples"])
    stats = {}
    for label, samples in rows.items():
        stats[label] = {}
        for metric in ("generation_ms_100", "replay_ms_300"):
            values = [row[metric] for row in samples]
            if not all(math.isfinite(x) and x > 0 for x in values):
                raise SystemExit(f"{label}: invalid {metric}")
            stats[label][metric] = {
                "n": len(values), "median": statistics.median(values),
                "min": min(values), "max": max(values),
            }
    return {"verified": EXPECTED, "timing": stats}


def compare_coverage(out):
    """Compile the same public consumer against both verified engine trees."""
    comparison = {}
    for label in ("baseline", "fixed"):
        directory = out / label
        scripts = directory / "scripts"
        shutil.copytree(ROOT / "scripts/goal-oracle", scripts / "goal-oracle")
        shutil.copy2(ROOT / "scripts/moonprobe_env.py", scripts)
        side = {}
        for name in ("goals", "enum"):
            entry = "verify-" + name + ".py"
            shutil.copy2(ROOT / "scripts" / entry, scripts)
            run = subprocess.run([sys.executable, "-B", scripts / entry, "--out", directory / name],
                                 cwd=directory, capture_output=True, timeout=240)
            (directory / (name + ".log")).write_bytes(run.stdout + run.stderr)
            # Disagreements are expected on the pinned checkout. A tool error
            # or a partial run must never be counted as a discovered bug.
            want = label == "fixed"
            if run.returncode != (0 if want else 1) or not (directory / name / "summary.json").is_file():
                raise SystemExit(f"Unexpected result in {label}/{name}.log")
            data = json.loads(run.stdout)
            if data["status"] != ("PASS" if want else "FAIL") or bool(data["failures"]) == want:
                raise SystemExit(f"Inconsistent results in {label}/{name}")
            side[name] = data
        if side["goals"]["engineSHA256"] != side["enum"]["engineSHA256"]:
            raise SystemExit("Coverage probes did not use the same source")
        comparison[label] = side
    for name in ("goals", "enum"):
        old, new = (comparison[side][name] for side in ("baseline", "fixed"))
        for key in ("seed", "caseLimit", "fixtures", "inputsSHA256"):
            if old[key] != new[key]:
                raise SystemExit("Coverage workload changed: " + key)
    return comparison


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dir", type=Path, help="Local export of the pinned tree")
    parser.add_argument("--out", type=Path, help="New scratch directory for builds and timings")
    parser.add_argument("--coverage", action="store_true", help="Also compare obligation and enum coverage")
    parser.add_argument("--summarize", type=Path, help="Verify existing raw samples only")
    args = parser.parse_args()
    if args.summarize:
        print(json.dumps(summarize(args.summarize), indent=2))
        return
    if args.out:
        out = args.out.resolve()
        out.mkdir(parents=True, exist_ok=False)
    else:
        work = ROOT / "work"
        work.mkdir(exist_ok=True)
        out = Path(tempfile.mkdtemp(prefix="engine-compare-", dir=work))
    print(f"Evidence: {out}", flush=True)
    tmp = out / "tmp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp), TMPDIR=str(tmp), GIT_NO_LAZY_FETCH="1")
    baseline = local_source(args.baseline_dir) if args.baseline_dir else pinned_source()
    if source_digest(baseline) != BASE_DIGEST:
        raise SystemExit("Baseline input digest does not match " + BASE)
    fixture = (ROOT / "examples/extract-deadline.json").read_text(encoding="utf-8")
    if sha(fixture.encode()) != FIXTURE_DIGEST:
        raise SystemExit("Unexpected extract-deadline.json content")
    template = (ROOT / "scripts/engine-bench/probe.mbt.in").read_text(encoding="utf-8")
    probe = template.replace("__FIXTURE_JSON__", json.dumps(fixture.replace("\n", " ")))
    current = local_source(ROOT)
    versions = subprocess.check_output(["moon", "version", "--all"], cwd=out,
                                       encoding="utf-8").splitlines()
    lock = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    if not all(any(line.startswith(k + " " + lock[k]) for line in versions)
               for k in ("moon", "moonc")):
        raise SystemExit("Use moon and moonc from toolchain.lock.json")
    metadata = {
        "baseline_commit": BASE, "baseline_digest": BASE_DIGEST,
        "current_digest": source_digest(current), "fixture_digest": FIXTURE_DIGEST,
        "probe_digest": sha(probe.encode()), "moon": lock["moon"], "moonc": lock["moonc"],
        "node": subprocess.check_output(["node", "--version"], cwd=out, text=True).strip(),
        "platform": [platform.system(), platform.machine()], "order": ORDER,
    }
    binaries = {label: build(out / label, files, probe)
                for label, files in [("baseline", baseline), ("fixed", current)]}
    for label, path in measurements(out):
        result = subprocess.check_output(["node", str(binaries[label])], cwd=out, timeout=180)
        path.write_bytes(result)
    summary = {**metadata, **summarize(out)}
    if args.coverage:
        summary["coverage"] = compare_coverage(out)
    text = json.dumps(summary, indent=2)
    (out / "summary.json").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    use_sdk(ROOT)
    main()
