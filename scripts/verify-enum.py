"""Independently check scalar enum coverage and the actual cases referenced by each goal."""

import argparse
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from moonprobe_env import use_sdk

SEED, CASES = 31, 200
BOUND = (1 << 53) - 1
PATH = "/input_schema/properties/v"
ENUM = {"code": "ENUM", "path": "/v"}


def subsets(name, kind, values, **bounds):
    """Every nonempty subset of a small domain, including the whole domain."""
    for size in range(1, len(values) + 1):
        for i, members in enumerate(itertools.combinations(values, size)):
            yield f"{name}-{size}-{i}", dict(type=kind, enum=list(members), **bounds)


def fixtures():
    yield from subsets("integer", "integer", list(range(-2, 3)), minimum=-2.2, maximum=2.9)
    yield from subsets("bool", "boolean", [True, False])
    yield "null", dict(type="null", enum=[None])
    # Adjacent numbers on both sides of a power of two, and across zero.
    for tag, anchor in (("positive", 1.), ("negative", -1.), ("zero", 0.)):
        vals = [math.nextafter(anchor, -math.inf), anchor]
        for _ in range(2):
            vals.append(math.nextafter(vals[-1], math.inf))
        yield from subsets(tag, "number", vals, minimum=vals[0], maximum=vals[-1])
    for sign, edge in ((1, "minimum"), (-1, "maximum")):
        for kind in ("integer", "number"):
            label = f"{kind}-{edge}"
            yield label + "-far", dict(type=kind, enum=[sign * 2048], **{edge: sign * 2048})
            yield label + "-limit", dict(type=kind, enum=[sign * BOUND], **{edge: sign * BOUND})
            tail = [sign * (BOUND - i) for i in range(64)]
            yield label + "-full64", dict(type=kind, enum=tail, **{edge: tail[-1]})
            yield label + "-hole", dict(type=kind, enum=tail[:37] + tail[38:], **{edge: tail[-1]})
            yield label + "-gap65", dict(type=kind, enum=tail[1:] + [sign * (BOUND - 64)],
                                         **{edge: sign * (BOUND - 64)})
    yield "duplicates", dict(type="integer", minimum=0, maximum=1, enum=[0, 0.0, -0.0])
    yield "zero-bounds", dict(type="number", minimum=-0., maximum=0., enum=[0.])
    yield "one-fraction", dict(type="integer", maximum=-4096.5, enum=[-4097])
    yield "one-unbounded", dict(type="number", minimum=1000., enum=[1000.])
    yield "single-adjacent", dict(type="number", minimum=1., maximum=math.nextafter(1., 2.),
                                  enum=[1., math.nextafter(1., 2.)])

    for name, lo, hi, values in [
        ("empty", 0, 0, [""]),
        ("no-endpoints", 0, 4, ["ab", "猫"]),
        ("lower", 1, 3, ["😀", "界", "e\u0301"]),
        ("upper", 1, 3, ["👩\u200d💻", "e\u0301"]),
        ("mixed", 1, 2, ["é", "e\u0301", "🔥", "汉字"]),
        ("escapes", 0, 1, ["", "\n", "\x00", "\\", '"']),
        ("astral-fixed", 2, 2, ["𐐷😀", "𐐷a"]),
        ("max-length", 1024, 1024, ["😀" * 1024]),
        ("single64", 1, 1, ["x", "界", "😀", "y", "\n"] + [chr(0x4e00 + i) for i in range(59)]),
    ]:
        yield name, dict(type="string", minLength=lo, maxLength=hi, enum=values)
    yield "over-limit", dict(type="integer", enum=list(range(65)))
    yield "empty-list", dict(type="boolean", enum=[])
    yield "wrong-type", dict(type="integer", enum=[True])
    yield "too-long", dict(type="string", minLength=1, maxLength=1, enum=["😀😀"])


def admissible(rule, x):
    """Test all constraints except enum. Python bool must not count as a number."""
    t = rule["type"]
    if t == "null":
        return x is None
    if t == "boolean":
        return type(x) is bool
    if t == "string":
        return isinstance(x, str) and rule["minLength"] <= len(x) <= rule["maxLength"]
    return (type(x) in (int, float) and math.isfinite(x) and abs(x) <= BOUND
            and rule.get("minimum", -BOUND) <= x <= rule.get("maximum", BOUND)
            and (t == "number" or x == math.floor(x)))


def rank(x):
    # Positive binary64 bit patterns are ordered by magnitude. Reflect the
    # negative half about zero so the two spellings of zero have one rank.
    bits, = struct.unpack(">Q", struct.pack(">d", abs(x)))
    return -bits if x < 0 else bits


def outside_exists(rule):
    n = len(set(rule["enum"]))
    kind = rule["type"]
    if kind == "string":
        # Any permitted positive length admits >64 different Unicode strings.
        return rule["maxLength"] > 0
    if kind in ("null", "boolean"):
        return n < (1 if kind == "null" else 2)
    lo, hi = rule.get("minimum", -BOUND), rule.get("maximum", BOUND)
    if kind == "integer":
        return n < math.floor(hi) - math.ceil(lo) + 1
    return n < rank(hi) - rank(lo) + 1


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(name, rule, result):
    members = rule["enum"]
    if not 1 <= len(members) <= 64 or not all(admissible(rule, x) for x in members):
        require(result.get("invalid", "").startswith(PATH + "/enum:"), "expected enum rejection")
        return {"rejected": True}
    require(result.get("name") == name, result.get("invalid") or result.get("error") or "wrong fixture")
    coverage, cases = result["coverage"], result["cases"]
    targets = [g for g in coverage["targets"] if g["rule"] in ("ENUM", "LENGTH")]
    excluded = [g for g in coverage["excluded"] if g["rule"] in ("ENUM", "LENGTH")]
    active = {("ENUM", f"member_{i}") for i in range(len(members))}
    inactive = set()
    outside = outside_exists(rule)
    (active if outside else inactive).add(("ENUM", "outside"))
    reachable = []
    if rule["type"] == "string":
        lengths = set(map(len, members))
        for n in sorted({rule["minLength"], rule["maxLength"]}):
            (active if n in lengths else inactive).add(("LENGTH", f"valid_{n}"))
            if n in lengths:
                reachable.append(n)
    for goals, wanted, status in ((targets, active, "covered"), (excluded, inactive, "not_applicable")):
        found = {(g["rule"], g["kind"]) for g in goals}
        require(len(goals) == len(wanted) and found == wanted,
                f"{status} goal mismatch {sorted(found ^ wanted)}")
        require(all(g["schema_path"] == PATH and g["status"] == status for g in goals),
                f"wrong {status} path or status")
    require(coverage["complete"] and coverage["uncovered"] == 0, "incomplete at full case budget")
    for g in targets:
        index = g["case_index"]
        require(type(index) is int and 0 <= index < len(cases), "bad case_index")
        case = cases[index]
        expected = ENUM if g["kind"] == "outside" else None
        require(g["path"] == "/v" and case["index"] == index and g["expected"] == expected
                and case["expected"] == expected and set(case["args"]) == {"v"}, "bad witness link")
        value = case["args"]["v"]
        require(admissible(rule, value), "witness violates another constraint")
        if g["kind"] == "outside":
            require(value not in members, "outside is a member")
        elif g["rule"] == "ENUM":
            require(value == members[int(g["kind"].removeprefix("member_"))], "wrong enum member")
        else:
            require(value in members and g["kind"] == f"valid_{len(value)}", "wrong length witness")
    require(sum(c["expected"] == ENUM for c in cases) == int(outside), "wrong outside case count")
    return {"members": len(members), "outside": outside, "lengths": reachable,
            "excludedLengths": sum(k == "LENGTH" for k, _ in inactive)}


def run(out, target, rows):
    tmp = out / "tmp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp), TMPDIR=str(tmp), GIT_ALLOW_PROTOCOL="file",
                      NODE_DISABLE_COMPILE_CACHE="1")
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
    template = (ROOT / "scripts/goal-oracle/enum.mbt.in").read_text(encoding="utf-8")
    specs = [dict(name=k, adapter_id="echo", input_schema=dict(
        type="object", properties={"v": rule}, required=["v"], additionalProperties=False))
             for k, rule in rows]
    inputs = [json.dumps(s, separators=(",", ":"), allow_nan=False) for s in specs]
    (out / "inputs.jsonl").write_bytes(("\n".join(inputs) + "\n").encode())
    literals = "\n".join(f"    {json.dumps(s)}," for s in inputs)
    source = template.replace("__SEED__", str(SEED)).replace("__CASES__", str(CASES))
    (probe / "main.mbt").write_text(source.replace("__SPECS__", literals), encoding="utf-8")
    proc = subprocess.run(["moon", "run", "probe", "--target", target, "--deny-warn"],
                          cwd=work, capture_output=True, timeout=180)
    (out / "probe.jsonl").write_bytes(proc.stdout)
    (out / "build.log").write_bytes(proc.stderr)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace")[-1500:])
    return digest.hexdigest(), [json.loads(line) for line in proc.stdout.splitlines()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="New output directory")
    parser.add_argument("--target", choices=("wasm-gc", "wasm", "js"), default="wasm-gc")
    args = parser.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    rows = list(fixtures())
    digest, results = run(out, args.target, rows)
    checks, failures = {}, []
    for (name, rule), result in zip(rows, results, strict=True):
        try:
            checks[name] = verify(name, rule, result)
        except (KeyError, TypeError, ValueError) as exc:
            checks[name] = {"error": str(exc)}
            failures.append(name)
    # Counts below include only successful fixture checks.
    report = dict(status="FAIL" if failures else "PASS", target=args.target,
                  engineSHA256=digest, seed=SEED, caseLimit=CASES, fixtures=len(rows),
                  inputsSHA256=hashlib.sha256((out / "inputs.jsonl").read_bytes()).hexdigest(),
                  probeSHA256=hashlib.sha256((out / "probe.jsonl").read_bytes()).hexdigest(),
                  passed=len(rows) - len(failures),
                  rejected=sum(c.get("rejected", False) for c in checks.values()),
                  members=sum(c.get("members", 0) for c in checks.values()),
                  outside=sum(c.get("outside") is True for c in checks.values()),
                  exhausted=sum(c.get("outside") is False for c in checks.values()),
                  lengthWitnesses=sum(len(c.get("lengths", [])) for c in checks.values()),
                  excludedLengths=sum(c.get("excludedLengths", 0) for c in checks.values()),
                  failures=failures)
    (out / "summary.json").write_text(json.dumps({**report, "checks": checks}, indent=2)
                                      + "\n", encoding="utf-8")
    print(json.dumps(report))
    return int(bool(failures))


if __name__ == "__main__":
    use_sdk(ROOT)
    sys.exit(main())
