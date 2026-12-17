"""Verify asynchronous JSON Lines reads and bounded queue consumers."""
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
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
from moonprobe_env import use_sdk

CACHE = ROOT / "work" / "stream-cache"
PINS = {
    "jsonl": {
        "commit": "dbe28c5b21efab23820dced2a2f10944ef77de9a",
        "tree": "e80b9b996b4ec297f98edfcea790fda15e0f3180",
        "objects": {"jsonl.mbt": "75a291891d5f2c9af256a039cb5e627851b3c0cd"},
    },
    "async": {
        "commit": "00aa493c5a674988dc0f4dc3f9bf0a0e654427ac",
        "tree": "c6a1b47ba65fbab29d63ea9f8453106301801e8a",
        "objects": {"src": "d18fe8a987bcaf16085218e5414792eb774ef7af",
                    "src/io": "4b3f9ecb0563775756a845a6b2a01283450ba127"},
    },
}
EXPORTS = {
    "jsonl": ["jsonl.mbt", "jsonl_test.mbt", "jsonl_wbtest.mbt", "moon.pkg", "README.mbt.md"],
    "async": ["src"],
}
EXPECTED = {
    "cases": 19, "checked": 142, "readErrorCases": 4, "readErrorPlans": 19,
    "observations": 606, "pauses": 4226, "dataReads": 3654, "eofReads": 488,
    "readErrors": 84, "boundaries": 3066, "capacitySplits": 22,
}
DIFFERENCE = {"kind": "EVENT_COUNT", "event": 1, "control": "OK", "observed": "OK",
              "expectedItem": "2", "actualItem": None}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def upstream(name, source, offline, lab, run):
    pin = PINS[name]
    commit, tree = pin["commit"], pin["tree"]
    repo = source.resolve() if source else CACHE / (name + ".git")
    git = ("git", "-C", repo)
    if source:
        require(offline and repo.is_dir(), "local sources require --offline and a Git directory")
    else:
        if not repo.exists():
            require(not offline, f"{name} cache missing, pass --{name}-source")
            CACHE.mkdir(parents=True, exist_ok=True)
            run(name + "-init", "git", "init", "--bare", repo)
        require(run(name + "-bare", *git, "rev-parse", "--is-bare-repository") == "true",
                "expected a bare " + name + " cache")
        if not offline and not run(name + "-cached", *git, "rev-parse", "--verify",
                                   "--quiet", commit + "^{commit}", accept=(0, 1)):
            remote = "https://github.com/moonbitlang/" + name + ".git"
            run(name + "-fetch", *git, "-c", "credential.helper=", "-c", "http.extraHeader=",
                "fetch", "--no-tags", "--no-recurse-submodules", "--depth=1", remote,
                commit + ":refs/heads/pinned")
    require(run(name + "-tree", *git, "rev-parse", "--verify", commit + "^{tree}") == tree,
            "unexpected " + name + " tree")
    for path, digest in pin["objects"].items():
        label = name + "-" + path.replace("/", "-")
        require(run(label, *git, "rev-parse", "--verify", tree + ":" + path) == digest,
                "unexpected " + name + " object " + path)
    # Use only pinned Git objects. A dirty checkout and untracked local files
    # cannot enter the workspace. The upstream examples and hooks are omitted.
    data = run(name + "-archive", *git, "archive", "--format=zip", tree, "--",
               "moon.mod", "LICENSE", "README.md", *EXPORTS[name], binary=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            path = lab / name / entry.filename
            require(path.resolve().is_relative_to(lab / name), "unexpected archive path")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(archive.read(entry))


def verify(out, args):
    use_sdk(ROOT)
    lab, temp = out / "workspace", out / "tmp"
    lab.mkdir()
    temp.mkdir()
    env = dict(os.environ, TMP=str(temp), TMPDIR=str(temp), TEMP=str(temp),
               XDG_CACHE_HOME=str(temp / "cache"))
    # A local source is read directly. No credential helper, inherited Git
    # overrides or lazy network fetch are needed to inspect these public trees.
    git_env = {k: v for k, v in env.items() if not k.startswith(("GIT_", "SSH_"))}
    git_env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_ALLOW_PROTOCOL="file" if args.offline else "https",
                   GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                   HOME=str(temp), USERPROFILE=str(temp), GIT_OPTIONAL_LOCKS="0",
                   GIT_TERMINAL_PROMPT="0")

    def run(label, *command, binary=False, accept=(0,)):
        p = subprocess.run(command, cwd=lab, env=git_env if command[0] == "git" else env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=240)
        (out / (label + ".stderr")).write_bytes(p.stderr)
        (out / (label + ".exit")).write_text(str(p.returncode) + "\n", encoding="utf-8")
        if not binary:
            (out / (label + ".stdout")).write_bytes(p.stdout)
        require(p.returncode in accept, f"{label} exited {p.returncode}, inspect {label}.stderr")
        return p.stdout if binary else p.stdout.decode("utf-8").strip()

    pin = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    versions = run("toolchain", "moon", "version", "--all")
    for name in ("moon", "moonc"):
        require(name + " " + pin[name] in versions, name + " version mismatch")
    require(args.offline or not (args.jsonl_source or args.async_source),
            "use --offline with explicit local repositories")
    for name, source in (("jsonl", args.jsonl_source), ("async", args.async_source)):
        upstream(name, source, args.offline, lab, run)
    for package in ("engine", "stream"):
        shutil.copytree(ROOT / package, lab / "probe" / package)
    shutil.copyfile(ROOT / "moon.mod", lab / "probe" / "moon.mod")
    consumer = lab / "consumer"
    consumer.mkdir()
    for name in ("moon.mod", "moon.pkg", "main.mbt", "reader.mbt", "injected.mbt"):
        shutil.copyfile(ROOT / "integration" / "jsonl" / name, consumer / name)
    (lab / 'frames').mkdir()
    for name in ('moon.mod', 'moon.pkg', 'main.mbt'):
        shutil.copyfile(ROOT/'integration/frames'/name, lab/'frames'/name)
    (lab / "moon.work").write_text('members = ["./probe", "./async", "./jsonl", "./consumer", "./frames"]\n',
                                   encoding="utf-8")
    save(out / "inputs.json", {p.relative_to(lab).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted(lab.rglob("*")) if p.is_file()})
    run("format", "moon", "fmt", "consumer", "--check")
    options = ("--target", "wasm", "--frozen")
    tests = run("official", "moon", "test", "jsonl", *options)
    require(tests == "Total tests: 10, passed: 10, failed: 0.", "unexpected jsonl test summary")
    result = json.loads(run("consumer", "moon", "run", "consumer", *options, "--release"))
    require(result["status"] == "PASS" and result["jsonl"] == EXPECTED,
            "unexpected reader or replay counts")
    injected = result["injected"]
    witness = injected["witness"]
    require(injected["replayed"] == "FAIL" and injected["restored"] == "PASS"
            and witness["format"] == 1 and witness["status"] == "FAIL"
            and witness["original"] == witness["bytes"] == "MQoy"
            and witness["originalCuts"] == [1, 2] and witness["cuts"] == [2]
            and witness["difference"] == DIFFERENCE and witness["checked"] == 1
            and witness["attempts"] == 1 and witness["budgetHit"] is False,
            "unexpected positive control or portable witness")
    save(out / "witness.json", witness)
    frames = {}
    run("frame-format", "moon", "fmt", "frames", "--check")
    for target in ("js", "wasm"):
        row = json.loads(run("frames-"+target, "moon", "run", "frames", "--frozen",
                             "--target", target, "--release"))
        expected = {"wholeEvents":["AB","Z"], "status":"PASS", "cancelAt":3, "otherCalls":32,
                    "otherPlans":15, "errorAt":5, "before":"FAIL", "after":"PASS"}
        require(all(row[k] == v for k,v in expected.items()) and
                all(row[k] is True for k in ("cleanup","concurrent","cancelled","consumed","typedQueueError")),
                "channel cancellation or isolation on "+target)
        failure = row["witness"]
        require(failure["format"] == 1 and failure["status"] == "FAIL" and
                failure["original"] == failure["bytes"] == "AkFCAVo=" and
                failure["originalCuts"] == [1,2,3,4] and failure["cuts"] == [4] and
                failure["difference"] == dict(kind="CODE",event=-1,control="OK",observed="INCOMPLETE",
                                               expectedItem=None,actualItem=None), "frame parsing on "+target)
        frames[target] = row
    require(frames["js"] == frames["wasm"], "frame consumer backend disagreement")
    save(out / "frames.json", frames)
    return {**result, "frames": frames, "officialTests": 10, "target": "wasm", "pins": PINS,
            "moon": pin["moon"], "moonc": pin["moonc"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--offline", action="store_true", help="use local Git objects only")
    for name in PINS:
        parser.add_argument("--" + name + "-source", type=Path,
                            help="local " + name + " Git repository, requires --offline")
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
            subprocess.SubprocessError, zipfile.BadZipFile) as exc:
        result = {"status": "FAIL", "error": str(exc)}
    save(out / "summary.json", result)
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
