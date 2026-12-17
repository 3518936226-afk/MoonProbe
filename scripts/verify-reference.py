"""Compare public reference reductions with an independent byte/cut subsequence oracle."""
import argparse
from functools import lru_cache
import hashlib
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

FIXTURE = ROOT / "integration" / "reference-oracle"
BUDGETS = (0, 1, 2, 4, 8, 16, 24, 128, 4096)
MODES = ("all", "marker", "adjacent", "ab-pair", "first", "split", "first-chunk",
         "cuts-only", "two-or-empty", "ends", "u16", "u24", "bounded")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def allowed(mode, b):
    if mode == "u16":
        return len(b) % 2 == 0
    if mode == "u24":
        return len(b) % 3 == 0
    if mode == "bounded":
        return len(b) >= 2
    if mode == "utf8":
        try:
            b.decode()
        except UnicodeDecodeError:
            return False
    return True


def missing(mode, b, cuts):
    # In each fixture a failure has exactly one possible difference:
    # the first expected "ready" event did not appear.
    if mode == "marker":
        return b"A" in b
    if mode == "adjacent":
        return b"AB" in b
    if mode == "ab-pair":
        return b"AB" in b or b"AA" in b
    if mode == "first":
        return cuts[:1] == (1,) and b"A" in b
    if mode == "split":
        return bool(cuts) and b"AB" in b
    if mode == "first-chunk":
        return b.startswith(b"A") and (not cuts or cuts[0] >= 2)
    if mode == "cuts-only":
        return len(cuts) != 1
    if mode == "two-or-empty":
        return len(b) != 1
    if mode == "ends":
        return b.startswith(b"A") and b.endswith(b"A")
    return True


def subsets(items):
    for size in range(len(items) + 1):
        yield from combinations(items, size)


def fixtures():
    for mode in (*MODES, "utf8"):
        if mode == "utf8":
            inputs = (s.encode() for s in ("", "é", "雪", "🌙", "a雪", "雪é", "雪雪"))
        else:
            inputs = (bytes(xs) for n in range(6) for xs in product(b"AB", repeat=n))
        for b in inputs:
            if allowed(mode, b):
                for cuts in subsets(range(1, len(b))):
                    yield mode, b, cuts


def project(data, cuts, keep):
    # Retain byte positions first. A boundary can separate two consecutive
    # survivors exactly when an original cut lies between their positions.
    values = bytes(data[i] for i in keep)
    gaps = tuple(i + 1 for i, (left, right) in enumerate(zip(keep, keep[1:]))
                 if any(left < cut <= right for cut in cuts))
    return values, gaps


@lru_cache(maxsize=None)
def reachable(data, cuts, edit_bytes):
    positions = tuple(range(len(data)))
    paths = set()
    for keep in subsets(positions) if edit_bytes else [positions]:
        values, gaps = project(data, cuts, keep)
        for selected in subsets(gaps):
            paths.add((values, selected))
    return paths


def single_deletions(data, cuts, edit_bytes):
    for i in range(len(cuts)):
        yield data, cuts[:i] + cuts[i + 1:]
    if edit_bytes:
        for i in range(len(data)):
            yield project(data, cuts, tuple(j for j in range(len(data)) if j != i))


def evaluate(row, budgets, current):
    mode, text, offsets, failed, records = row
    data, cuts = text.encode(), tuple(offsets)
    size = len(data) + len(cuts)
    edit_bytes = mode != "cuts-only"
    key = (mode, data, cuts)
    require(allowed(mode, data) and failed is missing(mode, data, cuts), f"bad verdict {key}")
    require(len(records) == len(budgets), f"incomplete budgets {key}")
    space = reachable(data, cuts, edit_bytes)
    def eligible(b, c):
        return allowed(mode, b) and missing(mode, b, c)
    best = min((len(b), len(c)) for b, c in space if eligible(b, c)) if failed else None
    for budget, (reduced, selected, attempts, hit, minimal) in zip(budgets, records):
        b, c = reduced.encode(), tuple(selected)
        exact = failed and (size <= 12 and budget >= (1 << size) - 1 if current == "masks"
                            else budget >= len(space) - 1)
        require(type(attempts) is int and 0 <= attempts <= budget and type(hit) is bool,
                f"bad accounting {key} budget={budget}")
        require(minimal is (exact if current else None), f"bad minimal flag {key} budget={budget}")
        require((b, c) in space and allowed(mode, b) and failed is missing(mode, b, c),
                f"invalid deletion {key} budget={budget}")
        if not failed:
            require(not hit and not attempts and (b, c) == (data, cuts), f"changed pass {key}")
            continue
        score = len(b), len(c)
        if current and exact:
            require(score == best and not hit, f"non-minimal {key} budget={budget}, {score} vs {best}")
        if budget == 4096:
            require(not hit and not any(eligible(*p) for p in single_deletions(b, c, edit_bytes)),
                    f"unexpected unfinished reduction {key}")
        yield budget, score, best, attempts, hit, bool(minimal)


def check(payload, current=True):
    require(tuple(payload["budgets"]) == BUDGETS, "unexpected budget list")
    missing_rows = set(fixtures())
    require(len(missing_rows) == len(payload["rows"]) == 7751, "wrong corpus size")
    counts = {str(k): dict(attempts=0, hits=0, gaps=0, certified=0) for k in BUDGETS}
    sizes = {k: {} for k in BUDGETS}
    for row in payload["rows"]:
        key = row[0], row[1].encode(), tuple(row[2])
        require(key in missing_rows, f"unexpected or repeated input {key}")
        missing_rows.remove(key)
        for budget, score, best, attempts, hit, minimal in evaluate(row, BUDGETS, current):
            totals = counts[str(budget)]
            totals["attempts"] += attempts
            totals["hits"] += int(hit)
            totals["gaps"] += int(score != best)
            totals["certified"] += int(minimal)
            sizes[budget][key] = score
    require(not missing_rows and all(len(x) == 5712 for x in sizes.values()), "missing results")
    # Retain the old power-of-two boundaries to compare strategies on identical inputs.
    require(len(payload["boundary"]) == 14, "missing boundary cases")
    for size, row in enumerate(payload["boundary"]):
        n = (size + 2) // 2 if size else 0
        mode = "all" if not size else "marker" if size < 3 else "split"
        require(row[:4] == [mode, "ABAAAAA"[:n], list(range(1, size - n + 1)), True],
                f"bad boundary case {size}")
        cap = min(4096, max(1, (1 << size) - 1))
        require(len(list(evaluate(row, [cap-1, cap], current))) == 2, "missing threshold result")
    return counts, sizes



def measure(before, after):
    output = {}
    for k in BUDGETS:
        left, right = before[k], after[k]
        smaller = sum(right[case] < score for case, score in left.items())
        larger = sum(right[case] > score for case, score in left.items())
        output[str(k)] = dict(smaller=smaller, same=len(left)-smaller-larger, larger=larger)
    return output


def historical(root, source, label):
    counts, sizes = check(json.loads(source.read_text(encoding="utf-8")), current="masks" if label == "masks" else False)
    record = {"reduce": digest(root / "stream/reduce.mbt"),
              "reference": digest(root / "stream/reference.mbt"),
              "stdout": digest(source), "budgets": counts}
    if label == "masks":
        record["exact"] = digest(root / "stream/exact.mbt")
    return record, sizes



def recover_strategy(label, probe):
    """Restore the earlier strategy inside a fresh consumer copy.
    The copied current tree is not an earlier release. The reconstructed
    files and their entire output must match the historical hashes.
    """
    revisions = json.loads((FIXTURE / "revisions.json").read_bytes())[label]
    for name in revisions:
        source = probe / "stream" / name
        change = revisions[name]
        require(digest(source) == change["source"], "use the matching released fixture for "+name)
        lines = source.read_text(encoding="utf-8").splitlines(keepends=True)
        for start, end, replacement in reversed(change["replace"]):
            require(0 <= start <= end <= len(lines), "invalid historical line range")
            lines[start:end] = [replacement]
        source.write_bytes("".join(lines).encode("utf-8"))


def workspace(root, dest):
    (dest / "probe").mkdir(parents=True)
    (dest / "consumer").mkdir()
    for package in ("stream", "engine"):
        shutil.copytree(root / package, dest / "probe" / package)
    shutil.copyfile(root / "moon.mod", dest / "probe/moon.mod")
    for name in ("main.mbt", "moon.mod", "moon.pkg"):
        shutil.copyfile(FIXTURE / name, dest / "consumer" / name)
    (dest / "moon.work").write_text('members = ["./probe", "./consumer"]\n', encoding="utf-8")


def verify(out, options):
    use_sdk(ROOT)
    temp = out / "tmp"
    temp.mkdir()
    env = dict(os.environ, TEMP=str(temp), TMPDIR=str(temp), TMP=str(temp),
               NODE_COMPILE_CACHE=str(temp / "node"), XDG_CACHE_HOME=str(temp / "cache"))

    def run(cwd, label, *command):
        result = subprocess.run(command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, timeout=240)
        (out / (label + ".stdout")).write_bytes(result.stdout)
        (out / (label + ".stderr")).write_bytes(result.stderr)
        (out / (label + ".exit")).write_text(str(result.returncode) + "\n", encoding="utf-8")
        require(result.returncode == 0, f"{label} exited {result.returncode}, inspect {label}.stderr")
        return result.stdout.decode("utf-8").strip()

    lock = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    versions = run(out, "toolchain", "moon", "version", "--all")
    for name in ("moon", "moonc"):
        require(name + " " + lock[name] in versions, name + " version mismatch")
    node = run(out, "node", "node", "-v")
    require(node == "v24.20.0", "expected Node 24.20.0")
    current = out / "current"
    workspace(ROOT, current)
    save(out / "inputs.json", {p.relative_to(current).as_posix(): digest(p)
                               for p in sorted(current.rglob("*")) if p.is_file()})
    run(current, "format", "moon", "fmt", "consumer", "--check")
    command = ("moon", "run", "consumer", "--release", "--frozen", "--target")
    js = run(current, "js", *command, "js")
    require(js == run(current, "wasm-gc", *command, "wasm-gc"), "backend disagreement")
    counts, sizes = check(json.loads(js))
    save(out / "budgets.json", counts)
    # Historical numbers are labelled snapshots, not an assertion that old
    # sources were rebuilt in a checkout that contains only today's library.
    history = json.loads((FIXTURE / "history.json").read_text(encoding="utf-8"))
    rebuilt = {}
    for label in ("baseline", "intermediate", "masks"):
        root = getattr(options, label)
        if root is None and not options.history:
            continue
        lab = out / label
        workspace(root.resolve() if root else ROOT, lab)
        if root is None:
            recover_strategy(label, lab / "probe")
        run(lab, label, *command, "js")
        record, previous = historical(lab / "probe", out / (label + ".stdout"), label)
        require(record == history[label], label + " snapshot differs from recorded history")
        rebuilt[label] = previous
        save(out / (label + "-vs-current.json"), measure(previous, sizes))
    if "baseline" in rebuilt and "intermediate" in rebuilt:
        require(measure(rebuilt["baseline"], rebuilt["intermediate"]) == history["change"],
                "historical pairwise comparison changed")
    save(out / "progress.json", {"history": history, "rebuilt": list(rebuilt), "current": counts})
    return {
        "status": "PASS", "cases": 7751, "failures": 5712, "passes": 2039,
        "budgets": list(BUDGETS), "boundary": 28, "targets": ["js", "wasm-gc"],
        "full": counts["4096"], "default": counts["128"], "rebuilt": list(rebuilt),
        "moon": lock["moon"], "moonc": lock["moonc"], "node": node,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--history", action="store_true",help="rebuild the three recorded strategies in fresh copies")
    for name in ("baseline", "intermediate", "masks"):
        parser.add_argument("--" + name, type=Path, help="optional local " + name + " source root")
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
            subprocess.SubprocessError) as exc:
        result = {"status": "FAIL", "error": str(exc)}
    save(out / "summary.json", result)
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

