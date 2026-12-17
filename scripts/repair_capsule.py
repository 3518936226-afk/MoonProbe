"""Add the three release-mode RepairStream programs to the offline Node trial."""
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

reference = import_module("repair-reference")
require = reference.require
ROOT = Path(__file__).resolve().parents[1]

# Sorted {filename: SHA256} from the pinned root-library archive selection.
# No upstream corpus, benchmark, web client, prebuilt package or test is used.
LIBRARIES = {
    "before": "13e96b720ee93e1f09343622001787d0deb5b70b441a69830eccfd7d2c531537",
    "fixed": "563f84a95abaa0a7e32d6aedceda40b652758d33779b1ae4a628b0b72554af24",
    "current": "fdef0b45e1af97b8f5dec3685ce7a941668ef32bdb7fca232a7e80cb53bda09a",
}


def materialize(src, lab, label, version):
    """Use only verified inputs, never a workspace's previous build or scripts."""
    index = json.loads((src / "inputs.json").read_bytes())
    hashes = {k[9:]: v for k, v in index.items() if k.startswith("upstream/")}
    encoded = json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()
    require(sha256(encoded).hexdigest() == LIBRARIES[label], label + ": unexpected library")
    inputs = {"upstream/" + name: None for name in hashes}
    inputs["moon.work"] = b'members = ["./probe", "./upstream", "./consumer"]\n'
    inputs["probe/moon.mod"] = (ROOT / "moon.mod").read_bytes()
    for pkg in ("engine", "stream"):
        for p in (ROOT / pkg).iterdir():
            if p.name == "moon.pkg" or (p.suffix == ".mbt" and not p.name.endswith(("_test.mbt", "_wbtest.mbt"))):
                inputs[f"probe/{pkg}/{p.name}"] = p.read_bytes()
    consumer = ROOT / "integration/repair-reference"
    for name in ("main.mbt", "moon.mod", "moon.pkg"):
        data = (consumer / name).read_bytes()
        if name == "moon.mod":
            data = data.replace(b"ZSY2221/json_repair@0.5.0", b"ZSY2221/json_repair@" + version.encode())
        inputs["consumer/" + name] = data
    for key, expected in inputs.items():
        data = (src / key).read_bytes()
        require(sha256(data).hexdigest() == index[key], label + ": changed " + key)
        if expected is not None:
            require(data.replace(b"\r\n", b"\n") == expected.replace(b"\r\n", b"\n"),
                    label + ": rerun repair-reference.py for " + key)
        dest = lab / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)


def package_repair(workspace, capsule):
    """Call after compiled/ and LICENSES/ exist and before hashing the package."""
    summary = json.loads((workspace / "summary.json").read_bytes())
    pins = {k: {"commit": c, "tree": t, "version": v}
            for k, (c, t, v) in reference.history.PINS.items()}
    require(summary["status"] == "PASS" and summary["pins"] == pins, "unverified repair history")
    build = capsule.parent / "repair-build"
    build.mkdir()
    env = dict(os.environ, NODE_DISABLE_COMPILE_CACHE="1")
    env.pop(reference.KEY, None)
    source_notes = [
        "ZSY2221/json_repair (Apache-2.0). See json_repair.txt.",
        "Unmodified upstream root library compiled to JavaScript with the MoonBit JS backend.",
        "Each program includes the MoonProbe reference consumer. No endorsement is implied.",
    ]
    license_bytes = None
    for label, pin in pins.items():
        lab = build / label
        materialize(workspace / label, lab, label, pin["version"])
        license_text = (lab / "upstream/LICENSE").read_bytes()
        if license_bytes is None:
            license_bytes = license_text
        require(license_bytes == license_text, "different upstream license")
        cmd = ["moon", "build", "consumer", "--target", "js", "--release", "--frozen"]
        p = subprocess.run(cmd, cwd=lab, env=env, capture_output=True, timeout=180)
        require(p.returncode == 0, label + " release build failed: " + p.stderr[-900:].decode("utf8", "replace"))
        module = "moonprobe_repair_reference"
        data = (lab / "_build/js/release/build/example" / module / (module + ".js")).read_bytes()
        require(not re.search(rb"(?i)(?:\b[a-z]:[\\/]+(?:users|work)|/(?:home|users|tmp)/|file:///|sourceMappingURL=)", data),
                label + ": local path or source map in JS")
        file = capsule / "compiled" / ("repair-" + label + ".cjs")
        file.write_bytes(data)
        p = subprocess.run(["node", file.name], cwd=file.parent, env=env, capture_output=True, timeout=60)
        require(p.returncode == 0, label + ": repair release failed")
        report = json.loads(p.stdout)
        reference.validate(report, label)
        for target in reference.history.TARGETS:
            verified = json.loads((workspace / f"{label}-{target}.stdout").read_bytes())
            require(report == verified, label + ": release differs from verified " + target)
        if label == "before":
            env[reference.KEY] = json.dumps(report["comparison"], separators=(",", ":"))
        source_notes += ["", file.name + " (" + pin["version"] + ")",
                         "https://github.com/ZSY2221/moon_json_repair/tree/" + pin["commit"]]
    licenses = capsule / "LICENSES"
    (licenses / "json_repair.txt").write_bytes(license_bytes)
    (licenses / "json_repair-sources.txt").write_bytes(("\n".join(source_notes) + "\n").encode())
    shutil.copyfile(ROOT / "scripts/capsule/repair-demo.mjs", capsule / "repair-demo.mjs")
    return pins
