"""Observe every exact proposal via Reference.compare. No reducer internals are imported."""
import argparse
import base64
from hashlib import sha256
from itertools import combinations, product
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
from moonprobe_env import use_sdk


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def subsets(items):
    for size in range(len(items) + 1):
        yield from combinations(items, size)


def pieces(chunk):
    # Repeated-byte chunks have one distinct subsequence per length.
    if len(set(chunk)) <= 1:
        return [chunk[:k] for k in range(len(chunk) + 1)]
    return sorted(set(map(bytes, subsets(chunk))))


def alternatives(data, cuts, edit):
    # Pick subsequences inside each original chunk independently. Empty
    # chunks disappear. Retain any subset of surviving chunk boundaries.
    if not edit:
        return {(data, offsets) for offsets in subsets(cuts)} - {(data, cuts)}
    edges = (0, *cuts, len(data))
    choices = [pieces(data[a:b]) for a, b in zip(edges, edges[1:])]
    plans = set()
    for take in product(*choices):
        keep = [block for block in take if block]
        payload = b"".join(keep)
        gaps, pos = [], 0
        for block in keep[:-1]:
            pos += len(block)
            gaps.append(pos)
        plans.update((payload, c) for c in subsets(gaps))
    plans.remove((data, cuts))
    return plans


def corpus():
    # Every binary payload and every cut mask through length 5, with and
    # without the explicit byte-deletion opt-in.
    for n in range(6):
        for values in product((0, 255), repeat=n):
            for cuts in subsets(range(1, n)):
                for edit in (False, True):
                    yield bytes(values), cuts, edit
    for data, cuts in [
        (b"AABAAABB", (1, 3, 5, 7)),
        (b"\x80\x00\xff\x80\x00|\xff", (1, 2, 5)),
        (b"ABABABA", (1, 2, 3, 4, 5, 6)),
        (b"X" * 8, tuple(range(1, 8))),
        (b"X" * 126, (63,)),
        (b"A" * 4096, ()),
        (bytes(range(12)), ()),
        (bytes(range(13)), ()),
    ]:
        yield data, cuts, True
    yield b"B" * 4096, tuple(range(1, 13)), False
    yield b"C" * 4096, tuple(range(1, 14)), False
    yield b"D" * 4096, (), False


def trials():
    for data, cuts, edit in corpus():
        choices = alternatives(data, cuts, edit)
        cap = len(choices)
        budgets = [min(cap, 4096)]
        if 0 < cap <= 4096:
            budgets.append(cap - 1)
        for budget in budgets:
            yield data, cuts, edit, budget, choices


def generated(rows):
    lines = ["///|", "fn examples() -> Array[(Bytes, Array[Int32], Bool, Int32)] {", "  ["]
    for data, cuts, edit, budget, _ in rows:
        if len(data) > 16:
            require(len(set(data)) == 1, "unsupported long fixture")
            code = f"Bytes::make({len(data)}, {data[0]})"
        else:
            code = 'b"' + ''.join(f'\\x{b:02x}' for b in data) + '"'
        lines.append(f"    ({code}, {list(cuts)}, {str(edit).lower()}, {budget}),")
    return "\n".join([*lines, "  ]", "}", ""])


def check(index, case, raw):
    data, cuts, edit, budget, choices = case
    minimal, hit, count, trace, estimate = json.loads(raw)
    tag = f"row {index} n={len(data)} cuts={cuts} edit={edit} budget={budget}"
    require(type(estimate) is int and estimate == (len(choices) if len(choices)<=4096 else -1),
            "wrong budget estimate " + tag)
    require(type(count) is int and 0 <= count <= budget and len(trace) == count + 2,
            "incorrect visit count " + tag)
    require(type(hit) is bool and type(minimal) is bool, "invalid flags " + tag)
    plans = []
    for payload, offsets in trace:
        if type(payload) is int:
            require(0 <= payload <= len(data), "invalid prefix " + tag)
            b = data[:payload]
        else:
            b = base64.b64decode(payload, validate=True)
        plans.append((b, tuple(offsets)))
    require(plans[0] == plans[-1] == (data, cuts), "incorrect confirmation " + tag)
    attempts = plans[1:-1]
    require(all(p in choices for p in attempts), "unreachable proposal " + tag)
    exact = budget >= len(choices)
    require(minimal is exact, "wrong certification " + tag)
    if exact:
        require(not hit and len(choices) == count and set(attempts) == choices,
                "missing or duplicate candidates " + tag)
        order = [(len(b), len(c)) for b, c in attempts]
        require(order == sorted(order), "candidate order " + tag)
    return count


def verify(out):
    use_sdk(ROOT)
    tmp = out / "tmp"
    tmp.mkdir()
    env = dict(os.environ, TEMP=str(tmp), TMPDIR=str(tmp), TMP=str(tmp),
               NODE_COMPILE_CACHE=str(tmp / "node"), XDG_CACHE_HOME=str(tmp / "cache"))

    def run(label, *cmd):
        proc = subprocess.run(cmd, cwd=out, capture_output=True, timeout=180, env=env)
        (out / (label + ".stdout")).write_bytes(proc.stdout)
        (out / (label + ".stderr")).write_bytes(proc.stderr)
        require(proc.returncode == 0, f"{label} exited {proc.returncode}, see {label}.stderr")
        return proc.stdout.replace(b"\r\n", b"\n")

    lock = json.loads((ROOT / "toolchain.lock.json").read_bytes())
    tools = run("toolchain", "moon", "version", "--all").decode()
    for k in ("moon", "moonc"):
        require(k + " " + lock[k] in tools, k + " version mismatch")
    (out / "probe").mkdir()
    shutil.copyfile(ROOT / "moon.mod", out / "probe/moon.mod")
    for p in ("stream", "engine"):
        shutil.copytree(ROOT / p, out / "probe" / p)
    (out / "consumer").mkdir()
    for name in ("main.mbt", "moon.mod", "moon.pkg"):
        shutil.copyfile(ROOT / "integration/distinct" / name, out / "consumer" / name)
    (out / "moon.work").write_bytes(b'members = ["./probe", "./consumer"]\n')
    rows = list(trials())
    code = generated(rows).encode()
    (out / "consumer/examples.mbt").write_bytes(code)
    run("fmt", "moon", "fmt", "consumer")
    targets = ["js", "wasm-gc", "wasm"]
    results = [run(t, "moon", "run", "consumer", "--target", t, "--release", "--frozen",
                   "--deny-warn") for t in targets]
    require(all(row == results[0] for row in results), "backend disagreement")
    actual = results[0].splitlines()
    require(len(actual) == len(rows), "missing or extra rows")
    counts = [check(i, row, actual[i]) for i, row in enumerate(rows)]
    exact = [i for i, (_, _, _, b, c) in enumerate(rows) if b >= len(c)]
    overflow = sum(len(c) > 4096 for _, _, _, _, c in rows)
    require((len(rows), len(exact), overflow, sum(counts[i] for i in exact))
            == (2687, 1375, 2, 41434), "fixture coverage has changed")
    return dict(status="PASS", targets=targets, fixtures=len(list(corpus())), rows=len(rows),
                complete=len(exact), below=len(rows)-len(exact)-overflow, overflow=overflow,
                fullVisits=sum(counts[i] for i in exact), visits=sum(counts),
                maxPayload=max(len(d) for d, *_ in rows), maxVisits=max(counts),
                observerCalls=2 * (sum(counts) + 2 * len(rows)),
                fixtureSHA256=sha256(code).hexdigest(), traceSHA256=sha256(results[0]).hexdigest(),
                moon=lock["moon"], moonc=lock["moonc"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    out = parser.parse_args().out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    try:
        result = verify(out)
    except (RuntimeError, ValueError, TypeError, OSError, subprocess.SubprocessError) as exc:
        result = dict(status="FAIL", error=str(exc))
    (out / "summary.json").write_bytes((json.dumps(result, indent=2)+"\n").encode())
    print(json.dumps(result))
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
