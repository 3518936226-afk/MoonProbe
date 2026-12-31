"""Run semantic mutations in disposable copies. Pass --jobs 2..4 for parallel builds."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from source_identity import source_identity

RULES=[
 ('M01_required','engine/ir.mbt','if !m.contains(k)','if false'),
 ('M02_extra_properties','engine/ir.mbt','else if !extra','else if false'),
 ('M03_fractional_integer','engine/ir.mbt',' && n.floor() == n',''),
 ('M04_minimum_endpoint','engine/ir.mbt','x < n','x <= n'),
 ('M05_maximum_endpoint','engine/ir.mbt','x > n','x >= n'),
 ('M06_utf16_length','engine/ir.mbt','x.char_length()','x.length()'),
 ('M07_enum_ignored','engine/ir.mbt','!a.contains(v)','false'),
 ('M08_array_items','engine/ir.mbt','validate_ir(sub, x, path=ptr(path, i.to_string()))','None'),
 ('M09_nested_property','engine/ir.mbt','validate_ir(sub, m[k], path=ptr(path, k))','None'),
 ('M10_output_unchecked','engine/adapters.mbt','if spec.output_ir is Some(schema)','if false && spec.output_ir is Some(schema)'),
 ('M11_changed_signature','engine/shrink.mbt','outcome.failure == Some(signature)','outcome.failure is Some(_)'),
 ('M12_fingerprint','engine/report.mbt','text(field(e, "schema_fingerprint")) != spec.fingerprint','false'),
 ('M13_goal_limit','engine/generator.mbt','self.items.length() >= 2000','self.items.length() > 2000'),
 ('M14_reduced_only','engine/report.mbt','run_adapter(spec, { ..c, args: original, }, adapter).failure','run_adapter(spec, c, adapter).failure'),
 ('M15_enum_length','engine/generator.mbt','text(v).char_length() == length','text(v).length() == length'),
 ('M16_alias','engine/adapters.mbt','(adapter.invoke)(snapshot_json(c.args))','(adapter.invoke)(c.args)'),
 ('M17_empty_error','engine/adapters.mbt','Err("") =>','Err("EMPTY_ERROR_CODE") =>'),
 ('M18_enum_gap','engine/generator.mbt','if outside is None {','if outside is None && false {'),
]


def invoke(scratch, env, name, args, timeout):
    """The native test driver reports failures as records, not process errors."""
    try:
        p = subprocess.run(args, cwd=scratch, env=env, capture_output=True,
                           text=True, encoding="utf-8", timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        (scratch / (name + ".log")).write_bytes((exc.stdout or b"") + (exc.stderr or b""))
        (scratch / (name + ".exit")).write_text("timeout\n", encoding="utf-8")
        raise
    # RC3 emits the native test protocol on stderr. Parse the same log we replay.
    log = p.stdout + p.stderr
    (scratch / (name + ".log")).write_text(log, encoding="utf-8")
    (scratch / (name + ".exit")).write_text(f"{p.returncode}\n", encoding="utf-8")
    if p.returncode:
        raise AssertionError(f"{scratch.name}: {name} exited {p.returncode}, see {name}.log")
    return log


def check_results(identifier, tests, events):
    # Counting rows alone would let one duplicated test hide a missing result.
    expected = {(file, i) for file, cases in tests.items() for i in range(len(cases))}
    if not expected or any(type(case["index"]) is not int or case["index"] != i
                           for cases in tests.values() for i, case in enumerate(cases)):
        raise AssertionError(f"{identifier}: invalid test metadata")
    started, finished = set(), set()
    failures = []
    for line in events.splitlines():
        if not line.startswith("{"):
            continue
        event = json.loads(line)
        kind = event.get("type")
        if kind not in ("start", "result"):
            continue
        key = event["file"], event["index"]
        if type(key[1]) is not int or key not in expected:
            raise AssertionError(f"{identifier}: unexpected test {key}")
        if kind == "start":
            if key in started:
                raise AssertionError(f"{identifier}: duplicate start {key}")
            started.add(key)
        else:
            if key not in started or key in finished or not isinstance(event.get("message"), str):
                raise AssertionError(f"{identifier}: invalid or duplicate result {key}")
            finished.add(key)
            if event["outcome"] != "return" or event["message"]:
                failures.append({k: event[k] for k in ("file", "index", "message")})
    if finished != expected:
        raise AssertionError(f"{identifier}: missing tests {sorted(expected - finished)}")
    return failures


def run_mutant(rule, out, home):
    identifier, file, old, new = rule
    scratch = out / identifier
    scratch.mkdir()
    temp = scratch / "work/tmp"
    temp.mkdir(parents=True)
    env = dict(os.environ, MOON_HOME=str(home), TEMP=str(temp), TMP=str(temp),
               TMPDIR=str(temp), XDG_CACHE_HOME=str(temp / "cache"))
    for folder in ("engine", "stream", "cmd", "scripts"):
        shutil.copytree(ROOT / folder, scratch / folder)
    shutil.copy2(ROOT / "moon.mod", scratch / "moon.mod")
    target = scratch / file
    source = target.read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise AssertionError(f"{identifier}: mutation must match exactly once")
    mutated = source.replace(old, new, 1)
    target.write_text(mutated, encoding="utf-8")
    invoke(scratch, env, "build", [
        "pwsh", "-NoProfile", "-File", str(scratch / "scripts/build-native.ps1"), "-Test",
    ], 180)
    metadata = scratch / "_build/native/release/test/engine/__whitebox_test_info.json"
    tests = json.loads(metadata.read_text(encoding="utf-8"))["tests"]
    selector = "/".join(f"{name}:0-{len(cases)}" for name, cases in tests.items())
    events = invoke(scratch, env, "tests", [str(scratch / "work/engine-tests.exe"), selector], 60)
    failures = check_results(identifier, tests, events)
    return {
        "id": identifier, "file": file,
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "mutated_sha256": hashlib.sha256(mutated.encode()).hexdigest(),
        "old": old, "new": new, "compiled": True,
        "status": "killed" if failures else "survived", "failed_tests": failures,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", nargs="?", type=Path, default=ROOT / "work/mutation-verification")
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    home = Path(os.environ.get("MOON_HOME", ROOT / "toolchain")).resolve()
    rows = []

    def record(row):
        rows.append(row)
        progress = out / "progress.tmp"
        progress.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        progress.replace(out / "progress.json")
        print(f"{row['id']}: {row['status']} ({len(row['failed_tests'])} failing tests)", flush=True)
        if row["status"] != "killed":
            raise AssertionError(row["id"] + " survived")

    # Match build-native.ps1's shared bundle guard. On a cold SDK only one
    # build can initialize it. All mutant outputs and temporary files are local.
    rules = iter(RULES)
    bundle = home / "lib/core/_build/native/release/bundle/json/json.mi"
    if args.jobs > 1 and not bundle.is_file():
        record(run_mutant(next(rules), out, home))
        if not bundle.is_file():
            raise RuntimeError("Native core bundle was not initialized")
    if args.jobs == 1:
        for rule in rules:
            record(run_mutant(rule, out, home))
    else:
        pool = ThreadPoolExecutor(max_workers=args.jobs)
        try:
            # Workers own only their scratch tree. One writer consumes futures
            # in definition order, regardless of which build finishes first.
            tasks = [pool.submit(run_mutant, rule, out, home) for rule in rules]
            for task in tasks:
                record(task.result())
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
    report = {
        "status": "passed", **source_identity(ROOT), "defined": len(RULES),
        "compiled": len(rows), "killed": sum(r["status"] == "killed" for r in rows),
        "survived": sum(r["status"] == "survived" for r in rows), "mutations": rows,
    }
    (out / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"All {len(RULES)} non-equivalent compiled mutations killed.", flush=True)


if __name__ == "__main__":
    main()
