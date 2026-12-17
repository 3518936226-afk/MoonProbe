"""Check the goal catalogue against closed-form counts, using only the public engine API."""

import argparse
import hashlib
import json
from math import comb, prod
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moonprobe_env import use_sdk

SEED, CASES, LIMIT = 31, 200, 2000
BOOL = {"type": "boolean"}
EMPTY = {"type": "string", "minLength": 0, "maxLength": 0}
KEYS = ("a", "a:b", "b:c", "c", "d", "e", "f", "g", "h")


def pairs(n):
    # All four presence assignments per unordered pair, up to eight siblings.
    return 4 * comb(n, 2) if n <= 8 else 0


def example(name, caps, leaf="bool", *, fixed=False, optional=0, required=0,
            closed=False, empty=False, zero=False):
    """caps run outermost first. None means no explicit upper bound."""
    # The widths here are <= 3, so first/middle/last span every index.
    widths = [3 if cap is None else cap for cap in caps]
    paths = prod(widths)
    # Two type/baseline goals plus lengths and out-of-range checks.
    # Positive fixed arrays exchange one length endpoint for one below-min test.
    cost = {None: 4, 0: 4, 1: 5, 2: 5, 3: 5}
    arrays = sum(prod(widths[:i]) * cost[c] for i, c in enumerate(caps))
    inner_pairs = children = skipped = 0
    if leaf == "bool":
        rule, per_path = BOOL, 2
    elif leaf == "fixed":
        rule = {"type": "string", "minLength": 1, "maxLength": 1}
        per_path = 5  # ACCEPT, TYPE, one LENGTH, MIN_LENGTH and MAX_LENGTH.
    elif leaf == "empty":
        rule, per_path = EMPTY, 4
    else:
        # The first four names include pairs ambiguous under naive ':' joining.
        n = int(leaf)
        rule = {"type": "object", "properties": dict.fromkeys(KEYS[:n], BOOL)}
        inner_pairs = pairs(n)
        children = 2 * n
        per_path = 2 + n + inner_pairs
        skipped = int(n > 8 and paths > 0)  # One exclusion per schema path.
    for cap in reversed(caps):
        rule = {"type": "array", "items": rule}
        if cap is not None:
            rule["maxItems"] = cap
            if fixed:
                rule["minItems"] = cap

    props = {"rows": rule, **{f"r{i}": BOOL for i in range(required)}}
    if empty:
        props["empty"] = EMPTY
    if zero:
        props["zero"] = {"type": "array", "maxItems": 0, "items": BOOL}
    mandatory = list(props)
    props.update(dict.fromkeys(KEYS[:optional], BOOL))
    root = {"type": "object", "properties": props, "required": mandatory}
    if closed:
        root["additionalProperties"] = False

    # Root ACCEPT, TYPE, REQUIRED(rows). Every Boolean sibling costs 1+2.
    base = 3 + closed + 3 * (optional + required) + pairs(optional)
    targets = base + 5 * (empty + zero) + arrays + paths * (per_path + children)
    inactive = int(0 in widths) + zero
    expected = dict(targets=targets, unique=targets, total=targets + inactive + skipped,
                    eligible=targets + skipped, not_applicable=inactive,
                    excluded=inactive + skipped, leaf_paths=paths, leaf_targets=paths * per_path,
                    pairwise=pairs(optional) + paths * inner_pairs)
    spec = {"name": name, "adapter_id": "echo", "input_schema": root}
    path = "/input_schema/properties/rows" + "/items" * len(caps)
    return spec, path, expected


def fixtures():
    for cap in (0, 1, 2, 3, None):
        tag = "open" if cap is None else str(cap)
        yield example("five-bool-" + tag, [cap] * 5)
        yield example("five-fixed-string-" + tag, [cap] * 5, "fixed")
        # A uniform six-layer maximum of 3 exceeds the separate sample limit.
        yield example("six-inner-" + tag, [2] + [None] * 4 + [cap])
        if cap != 3:
            yield example("six-bool-" + tag, [cap] * 6)
    yield example("equal-array-and-string", [2] * 5, "fixed", fixed=True)
    yield example("equal-zero-array", [2, 0, 3, 3, 3], fixed=True)
    yield example("equal-empty-string", [3] * 5, "empty")
    for n in (1, 2, 4, 8, 9):
        yield example(f"optional-{n}", [3, 3], n)
    # 1948 goals before padding. Exercise both unary and pairwise overflow.
    caps = [2] + [None] * 5
    yield example("pair-1999", caps, optional=4, required=5)
    yield example("pair-2000", caps, optional=4, required=5, closed=True)
    yield example("pair-2001", caps, optional=4, required=4, empty=True)
    yield example("unary-2001", caps, required=16, empty=True)
    # Reach the same boundary without exceeding 512 positions. Here 243
    # repeated string endpoints must be coalesced before late pair goals.
    for closed in (False, True):
        yield example(f"equal-pair-{2000 + closed}", [3] * 5, "fixed", optional=8,
                      required=12, empty=True, closed=closed)
    # An inactive ITEMS fact raises total to 2001 without spending a goal.
    yield example("inactive-2000", caps, required=14, empty=True, zero=True)
    yield example("inactive-2001", caps, required=14, empty=True, zero=True, closed=True)


def build(out, rows):
    temp = out / "tmp"
    temp.mkdir()
    os.environ.update(TMP=str(temp), TEMP=str(temp), TMPDIR=str(temp),
                      GIT_ALLOW_PROTOCOL="file")
    work = out / "workspace"
    (work / "engine").mkdir(parents=True)
    engine = ROOT / "engine"
    digest = hashlib.sha256()
    for src in [ROOT / "moon.mod", engine / "moon.pkg", *sorted(engine.glob("*.mbt"))]:
        name = src.relative_to(ROOT)
        data = src.read_bytes().replace(b"\r\n", b"\n")
        (work / name).write_bytes(data)
        digest.update(name.as_posix().encode() + b"\0" + data + b"\0")
    probe = work / "probe"
    probe.mkdir()
    (probe / "moon.pkg").write_text(
        'import { "3518936226-afk/moonprobe/engine" @engine, }\n'
        'pkgtype(kind: "executable")\n', encoding="utf-8")
    template = (ROOT / "scripts/goal-oracle/probe.mbt.in").read_text(encoding="utf-8")
    calls = [f'  check({json.dumps(json.dumps(s))}, "{path}", {SEED}, {CASES})'
             for s, path, _ in rows]
    (probe / "main.mbt").write_text(template.replace("__CALLS__", "\n".join(calls)),
                                    encoding="utf-8")
    cmd = ["moon", "run", "probe", "--target", "wasm-gc", "--deny-warn"]
    result = subprocess.run(cmd, cwd=work, capture_output=True, timeout=180)
    (out / "probe.jsonl").write_bytes(result.stdout)
    (out / "build.log").write_bytes(result.stderr)
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace")[-1500:])
    return digest.hexdigest(), [json.loads(line) for line in result.stdout.splitlines()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New directory for results and build")
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    rows = list(fixtures())
    digest, observed = build(out, rows)
    data = ("\n".join(json.dumps(s, separators=(",", ":")) for s, _, _ in rows) + "\n").encode()
    (out / "inputs.jsonl").write_bytes(data)
    report = dict(target="wasm-gc", engineSHA256=digest, seed=SEED, caseLimit=CASES,
                  inputsSHA256=hashlib.sha256(data).hexdigest(),
                  goalLimit=LIMIT, fixtures=len(rows), expectedBudgetErrors=0, failures=[])
    checks = []
    for (spec, _, counts), result in zip(rows, observed, strict=True):
        name = spec["name"]
        expected = counts
        if counts["targets"] > LIMIT:
            report["expectedBudgetErrors"] += 1
            expected = {"error": "GOAL_BUDGET"}
        actual = result["actual"]
        if "error" in actual:
            actual = {"error": actual["error"].split(" ", 1)[0]}
        passed = result["name"] == name and expected == actual
        if not passed:
            report["failures"].append(name)
        checks.append(dict(name=name, predicted=counts, actual=result["actual"], passed=passed))
    report["status"] = "FAIL" if report["failures"] else "PASS"
    (out / "summary.json").write_text(json.dumps({**report, "checks": checks}, indent=2)
                                      + "\n", encoding="utf-8")
    print(json.dumps(report))
    return int(bool(report["failures"]))


if __name__ == "__main__":
    use_sdk(ROOT)
    sys.exit(main())
