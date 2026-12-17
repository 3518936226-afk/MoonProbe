"""Exercise Step.run_async under large budgets, suspension, failure and cancellation."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
from moonprobe_env import use_sdk

# Phase, pass, observer error, cancellation, nonempty plans, suspension interval.
PHASES = [
    ("warm", 1, 1, 1, 16, 1),
    ("yield-all", 1, 0, 0, 8192, 1),
    ("throw-last", 0, 1, 0, 8192, 1),
    ("cancel-last", 0, 0, 1, 8192, 1),
    ("concurrent-max", 1, 1, 1, 8192, 17),
    *((f"round-{i}", 10, 10, 10, 64, 1) for i in range(12)),
    *((f"no-yield-{i}", 1, 0, 0, 8192, 0) for i in range(3)),
]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check_trace(text, target):
    lines = text.splitlines()
    require(len(lines) == len(PHASES) + 1 and lines[-1] == "DONE", target + " incomplete")
    rows = [json.loads(line) for line in lines[:-1]]
    totals = dict.fromkeys(("passed", "threw", "cancelled", "calls", "resumes"), 0)
    for row, (phase, passed, threw, cancelled, limit, interval) in zip(rows, PHASES):
        width = passed + threw + cancelled
        calls = 2 * (limit + 1)  # two controls, two samples per plan
        expected = (passed, threw, cancelled, width * calls,
                    width * (calls // interval) if interval else 0)
        require(row["phase"] == phase, target + " missing phase " + phase)
        for key, value in zip(totals, expected):
            require(row[key] == value, f"{target} {phase} unexpected {key}")
            totals[key] += value
    rounds = [r for r in rows if r["phase"].startswith("round-")]
    memory = {}
    if target in ("wasm", "native"):
        memory = {"metric": "linear memory capacity" if target == "wasm"
                  else "GNU wrapped malloc/free balance via _msize",
                  "duringBytes": [r["held"] for r in rounds],
                  "afterBytes": [r["post"] for r in rounds]}
    if target == "node-gc":
        memory = {"metric": "V8 heapUsed after forced GC",
                  "afterBytes": [r["heapBytes"] for r in rounds]}
    searches = totals["passed"] + totals["threw"] + totals["cancelled"]
    return {"searches": searches, **totals, "memory": memory or None}


def native(lab, run):
    # RC1's Windows OS event loop needs MSVC. Compile only the MoonBit steps
    # of the plan, then link the runtime files used by this in-memory driver.
    home = Path(os.environ["MOON_HOME"])
    require((home / "lib/core/_build/native/release/bundle/json/json.mi").is_file(),
            "bundle native core first (see integration/endurance/README.md)")
    flags = ("probe", "--target", "native", "--release", "--frozen", "--deny-warn")
    run("check", "moon", "check", *flags)
    plan = run("plan", "moon", "build", *flags, "--dry-run")
    sources = []
    for i, line in enumerate(plan.splitlines()):
        if not line.startswith(("moonc build-package ", "moonc link-core ")):
            continue
        args = [a.replace("$MOON_HOME", home.as_posix()) for a in shlex.split(line)]
        if "-all-pkgs" in args:
            args[args.index("-all-pkgs") + 1] = "./_build/native/release/check/all_pkgs.json"
        path = (lab / args[args.index("-o") + 1]).resolve()
        require(path.is_relative_to(lab / "_build"), "unexpected compiler output path")
        path.parent.mkdir(parents=True, exist_ok=True)
        run(f"compile-{i}", *args)
        if args[1] == "link-core":
            sources.append(path)
    require(len(sources) == 1, "expected one native executable")
    runtime = [home / "lib/runtime" / (s + ".c") for s in ("runtime", "env", "utf", "backtrace")]
    binary = lab / "probe.exe"
    run("link", "gcc", "-O2", "-fwrapv", "-fno-strict-aliasing", "-ffp-contract=off",
        "-DMOONBIT_ALLOCATOR=MOONBIT_ALLOCATOR_SYSTEM", "-I" + str(home / "include"),
        *sources, *runtime, "probe/meter.c", "-Wl,--wrap=malloc", "-Wl,--wrap=free",
        "-lm", "-lshell32", "-o", binary)
    return binary


def verify(out, args):
    require(not args.native or os.name == "nt", "--native requires Windows and MinGW GCC")
    use_sdk(ROOT)
    tmp, lab = out / "tmp", out / "workspace"
    tmp.mkdir()
    (lab / "lib").mkdir(parents=True)
    (lab / "probe").mkdir()
    env = dict(os.environ, TMP=str(tmp), TEMP=str(tmp), TMPDIR=str(tmp),
               NODE_DISABLE_COMPILE_CACHE="1", XDG_CACHE_HOME=str(tmp / "cache"))
    if args.native and env.get("MOONPROBE_GCC_BIN"):
        env["PATH"] = env["MOONPROBE_GCC_BIN"] + os.pathsep + env["PATH"]

    def run(label, *command):
        p = subprocess.run(command, cwd=lab, env=env, capture_output=True,
                           stdin=subprocess.DEVNULL, timeout=240)
        (out / (label + ".stdout")).write_bytes(p.stdout)
        (out / (label + ".stderr")).write_bytes(p.stderr)
        require(p.returncode == 0, f"{label} exited {p.returncode}, inspect {label}.stderr")
        return p.stdout.decode("utf-8").strip()

    pin = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    versions = run("sdk", "moon", "version", "--all")
    for tool in ("moon", "moonc"):
        require(tool + " " + pin[tool] in versions, tool + " version mismatch")
    shutil.copyfile(ROOT / "moon.mod", lab / "lib/moon.mod")
    for name in ("stream", "engine"):
        package = lab / "lib" / name
        package.mkdir()
        for path in [ROOT / name / "moon.pkg", *(ROOT / name).glob("*.mbt")]:
            shutil.copyfile(path, package / path.name)
    for name in ("moon.mod", "moon.pkg", "main.mbt", "meter.c", "memory.mjs"):
        shutil.copyfile(ROOT / "integration/endurance" / name, lab / "probe" / name)
    (lab / "moon.work").write_text('members = ["./lib", "./probe"]\n', encoding="utf-8")
    digest = hashlib.sha256()
    for path in sorted(p for p in lab.rglob("*") if p.is_file()):
        digest.update(path.relative_to(lab).as_posix().encode() + b"\0")
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    run("format", "moon", "fmt", "probe", "--check")
    reports = {}
    for target in ("wasm", "wasm-gc"):
        build = run("build-" + target, "moon", "build", "probe", "--target", target,
                    "--release", "--frozen", "--deny-warn", "--output-json")
        path = Path(json.loads(build)["path"])
        reports[target] = check_trace(run(target, "moonrun", path), target)
        if args.node_gc and target == "wasm-gc":
            replay = run("node-gc", "node", "--expose-gc", "probe/memory.mjs", path)
            reports["node-gc"] = check_trace(replay, "node-gc")
            reports["node-gc"]["node"] = run("node-version", "node", "--version")
    if args.native:
        binary = native(lab, run)
        reports["native"] = check_trace(run("native", binary), "native")
        reports["native"]["gcc"] = run("gcc-version", "gcc", "-dumpfullversion")
    return {"status": "PASS", "moon": pin["moon"], "moonc": pin["moonc"],
            "workspaceSha256": digest.hexdigest(), "inputBytes": 4096,
            "maxPlans": 8192, "maxPlanRuns": 9, "parallelRounds": 12, "parallelWidth": 30,
            "scope": "Cooperative RC1 scheduler without OS I/O. Memory is diagnostic only.",
            "measurements": reports}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="fresh output directory")
    parser.add_argument("--native", action="store_true", help="also link Windows MinGW runtime subset")
    parser.add_argument("--node-gc", action="store_true", help="also sample Wasm-GC under Node 24")
    args = parser.parse_args()
    out = args.out.resolve()
    try:
        out.mkdir(parents=True, exist_ok=False)
    except OSError:
        print(json.dumps({"status": "FAIL", "error": "use a fresh writable --out directory"}))
        return 1
    try:
        summary = verify(out, args)
    except (RuntimeError, KeyError, IndexError, ValueError, TypeError, OSError,
            SystemExit, subprocess.SubprocessError) as exc:
        print(exc, file=sys.stderr)
        summary = {"status": "FAIL", "error": str(exc) if isinstance(exc, RuntimeError)
                   else type(exc).__name__}
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, separators=(",", ":")))
    return int(summary["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())
