"""Reproduce two published fixes in the pre-release gaato/mttp SSE prototype."""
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
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
from moonprobe_env import use_sdk

# Share the public object store with verify-sse.py, without changing its pinned ref.
CACHE = ROOT / "work" / "stream-cache" / "mttp.git"
REMOTE = "https://github.com/gaato/mttp.git"
MODULE = "design/prototype/mttp"
TARGETS = ["js", "wasm-gc"]
PINS = {
    "utf8-before": ("a2579029ce05b02c03177cd87a4d62b5edba9d51",
                    "255dcca733b603f7a7c5e03fb55f05fdd8053939", "fee0c9a5b42152482d59934d5307de8be124d6bf"),
    "utf8-fixed": ("5487565f4aa2b225edc6639f6484615bd3f44f49",
                   "4c888f2ecc03f389670f7f698e7aacba69a8d8d5", "2b2060f24d5bcefaae8f802503082406b13b7153"),
    "fields-before": ("3ca551eed17aa7fc60b2605d993bda293bcbfa40",
                      "2be0f981ded041f760f05c25fc1778185fd63a78", "20a92f5d704282e69ea80051dcefb62aaa4d8832"),
    "fields-fixed": ("60c78df8f28d8201e2b8c634977fe4c3e69b9400",
                     "da9872a194901307189b07da7718e38c4418375d", "bac44fc80c6c5e2687378d382ed266685565eb75"),
}

# RC1 removed the old scalar method syntax. Add two local extensions only in
# the schema package. Never edit the imported parser, client or endpoint.
COMPAT = """///|
fn String::to_json(s : String) -> Json {
  Json::string(s)
}

///|
fn Int32::to_json(n : Int32) -> Json {
  Json::number(n.to_double())
}
"""


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def save(path, data):
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def prepare(run, offline, source):
    git = ("git", "-C", CACHE)
    if source:
        require(offline and source.is_dir(), "--source requires --offline and a local Git directory")
        for key, (rev, tree, _) in PINS.items():
            require(run(key + "-source", "git", "-C", source, "rev-parse", "--verify",
                        rev + "^{tree}") == tree, "wrong local tree for " + key)
    if not CACHE.exists():
        require(not offline or source, "missing mttp cache, seed with --offline --source <repo>")
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        run("init", "git", "init", "--bare", CACHE)
    require(run("bare", *git, "rev-parse", "--is-bare-repository") == "true",
            "expected a bare mttp cache")
    missing = []
    for key, (rev, _, _) in PINS.items():
        if not run(key + "-cached", *git, "rev-parse", "--verify", "--quiet",
                   rev + "^{commit}", accept=(0, 1)):
            missing.append(rev + ":refs/heads/sse-history/" + key)
    if missing:
        require(not offline or source, "missing prototype revisions in the offline mttp cache")
        run("fetch", *git, "-c", "credential.helper=", "-c", "http.extraHeader=",
            "fetch", "--depth=1", "--no-tags", "--no-recurse-submodules", "--update-shallow",
            source or REMOTE, *missing)
    for key, (rev, tree, subtree) in PINS.items():
        require(run(key + "-tree", *git, "rev-parse", "--verify", rev + "^{tree}") == tree,
                "wrong root tree for " + key)
        require(run(key + "-module", *git, "rev-parse", "--verify", tree + ":" + MODULE) == subtree,
                "wrong prototype module for " + key)


def workspace(run, lab, key):
    # This unpublished prototype predates the repository's root LICENSE.
    # Keep every upstream file, compiler diagnostic and binary in local work/.
    lab.mkdir()
    archive = run(key + "-export", "git", "-C", CACHE, "archive", "--format=zip",
                  PINS[key][2], "--", "moon.mod", "src", binary=True)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        for name in z.namelist():
            library = name.endswith(".mbt") and not name.endswith(("_test.mbt", "_wbtest.mbt"))
            if not library and Path(name).name not in {"moon.mod", "moon.pkg"}:
                continue
            dest = lab / "upstream" / name
            require(dest.resolve().is_relative_to(lab / "upstream"), "unexpected archive path")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(z.read(name))
    shim = lab / "upstream/src/schema/history_compat.mbt"
    require(not shim.exists(), "unexpected compatibility file in upstream tree")
    shim.write_text(COMPAT, encoding="utf-8")
    for package in ("stream", "engine"):
        shutil.copytree(ROOT / package, lab / "probe" / package)
    shutil.copyfile(ROOT / "moon.mod", lab / "probe/moon.mod")
    (lab / "consumer").mkdir()
    for name in ("moon.mod", "moon.pkg", "main.mbt"):
        shutil.copyfile(ROOT / "integration/sse-history" / name, lab / "consumer" / name)
    (lab / "moon.work").write_text('members = ["./upstream", "./probe", "./consumer"]\n', encoding="utf-8")


def expected(case, before):
    text = case == "utf8"
    payload = 'data: "é"\n\n'.encode() if text else b":\ndata:1\n\n"
    reduced = b"data:1\n\n" if before and not text else payload
    cuts = [8] if text else [2, 8]
    correct = ["é"] if text else ["1"]
    selected = (["��"] if text else []) if before else correct
    status = "FAIL" if before else "PASS"
    diff = {"kind": "EVENT" if text else "EVENT_COUNT", "event": 0, "control": "OK",
            "observed": "OK", "expectedItem": correct[0], "actualItem": "��" if text else None}
    comparison = {
        "format": 2, "reference": "sse-string/1" if text else "sse-integer/1", "status": status,
        "original": base64.b64encode(payload).decode(), "originalCuts": cuts,
        "bytes": base64.b64encode(reduced).decode(), "cuts": [] if before and not text else cuts,
        "difference": diff if before else None, "attempts": (1 if text else 1785) if before else 0,
        "budgetHit": False, "minimal": before,
    }
    return {"case": case, "partition": "FAIL" if before and text else "PASS",
            "checked": (1 if before else 2047) if text else 511, "exhaustive": not (before and text),
            "whole": [] if before and not text else correct, "selected": selected, "reduced": selected,
            "comparison": comparison, "replay": status, "originalDiff": before, "reducedDiff": before}



def verify(out, args):
    use_sdk(ROOT)
    builds = ROOT / "work" / "sse-history-build"
    builds.mkdir(parents=True, exist_ok=True)
    local = Path(tempfile.mkdtemp(dir=builds, prefix="trial-"))
    (out / "diagnostics.txt").write_text(local.relative_to(ROOT).as_posix() + "\n", encoding="utf-8")
    tmp = local / "tmp"
    tmp.mkdir()
    env = dict(os.environ, TEMP=str(tmp), TMPDIR=str(tmp), TMP=str(tmp),
               NODE_COMPILE_CACHE=str(tmp / "node"), XDG_CACHE_HOME=str(tmp / "cache"))
    env.pop("MOONPROBE_SSE_RECORD", None)
    env.pop("MOONPROBE_SSE_CASE", None)
    git_env = {k: v for k, v in env.items() if not k.startswith(("GIT_", "SSH_"))}
    git_env.update(GIT_ALLOW_PROTOCOL="file" if args.offline else "https",
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
                   HOME=str(tmp), USERPROFILE=str(tmp), GIT_OPTIONAL_LOCKS="0",
                   GIT_TERMINAL_PROMPT="0")

    def run(label, *cmd, cwd=local, accept=(0,), binary=False):
        p = subprocess.run(cmd, cwd=cwd, env=git_env if cmd[0] == "git" else env,
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=240)
        (local / (label + ".stderr")).write_bytes(p.stderr)
        (local / (label + ".exit")).write_text(str(p.returncode) + "\n", encoding="utf-8")
        if not binary:
            (local / (label + ".stdout")).write_bytes(p.stdout)
        require(p.returncode in accept, f"{label} exited {p.returncode}, inspect {label}.stderr via diagnostics.txt")
        return p.stdout if binary else p.stdout.decode("utf-8").strip()

    lock = json.loads((ROOT / "toolchain.lock.json").read_text(encoding="utf-8"))
    versions = run("toolchain", "moon", "version", "--all")
    for name in ("moon", "moonc"):
        require(name + " " + lock[name] in versions, name + " version mismatch")
    node = run("node", "node", "-v")
    require(node == "v24.20.0", "expected Node 24.20.0")
    prepare(run, args.offline, args.source.resolve() if args.source else None)
    data = {}
    for case in ("utf8", "fields"):
        env["MOONPROBE_SSE_CASE"] = case
        env.pop("MOONPROBE_SSE_RECORD", None)
        reports = {}
        for stage in ("before", "fixed"):
            key = case + "-" + stage
            lab = local / key
            workspace(run, lab, key)
            save(local / (key + "-inputs.json"),
                 {p.relative_to(lab).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in sorted(lab.rglob("*")) if p.is_file()})
            if key == "utf8-before":
                run("format", "moon", "fmt", "consumer", "--check", cwd=lab)
            for target in TARGETS:
                label = key + "-" + target
                result = json.loads(run(label, "moon", "run", "consumer", "--release",
                                        "--target", target, "--frozen", cwd=lab))
                require(result == expected(case, stage == "before"), "unexpected report for " + label)
                reports[label] = result
            if stage == "before":
                # Use one serialized record from JS as input on both fixed backends.
                witness = out / (case + "-witness.json")
                save(witness, reports[key + "-js"]["comparison"])
                env["MOONPROBE_SSE_RECORD"] = witness.read_text(encoding="utf-8")
        save(out / (case + "-reports.json"), reports)
        old, new = (reports[case + "-" + stage + "-js"] for stage in ("before", "fixed"))
        data[case] = {"partition": old["partition"], "checked": old["checked"],
                      "fixedChecked": new["checked"], "difference": old["comparison"]["difference"]["kind"],
                      "cuts": old["comparison"]["cuts"], "before": old["replay"], "fixed": new["replay"]}
    return {"status": "PASS", "cases": len(data), "targets": TARGETS,
            "prototype": MODULE, "revisions": len(PINS), "results": data,
            "commits": {k: rev for k, (rev, _, _) in PINS.items()},
            "moon": lock["moon"], "moonc": lock["moonc"], "node": node}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new evidence directory")
    parser.add_argument("--offline", action="store_true", help="local Git objects only")
    parser.add_argument("--source", type=Path, help="local repository with all four commits, requires --offline")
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

