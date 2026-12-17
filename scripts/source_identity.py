"""Identify this worktree or verify the raw bytes of a source ZIP export."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess


def unique_keys(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate key in SOURCE-SHA256.json")
    return fields


def source_identity(root, *, bindings=False):
    root = Path(root).resolve()
    # Git walks up the directory tree. Never inherit a containing checkout.
    if (root / ".git").exists():
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=root).decode("utf-8")

        top, commit = git("rev-parse", "--show-toplevel", "--verify", "HEAD^{commit}").splitlines()
        if Path(top).resolve() != root:
            raise ValueError("Git worktree does not match project root")
        result = {"source_kind": "git", "source_commit": commit}
        if bindings:
            tracked = git("ls-files", "-z").split("\0")
            # Limit untracked additions to project sources. Never walk work/ or SDK caches.
            extra = git("ls-files", "-oz", "--exclude-standard", "--",
                        "cmd", "engine", "stream", "scripts", "tools", "integration").split("\0")
            names = set(tracked) | {p for p in extra if p.endswith(
                (".mbt", ".mbt.in", ".c", ".h", ".py", ".mjs", ".ps1", "/moon.pkg"))}
            result["source_files_sha256"] = {
                p: sha256((root/p).read_bytes()).hexdigest() for p in sorted(names)
                if p and (root/p).is_file() and (root/p).resolve().is_relative_to(root)}
        return result

    index = root / "SOURCE-SHA256.json"
    if not index.is_file():
        raise ValueError("expected a Git checkout or SOURCE-SHA256.json at project root")
    raw = index.read_bytes()
    files = json.loads(raw, object_pairs_hook=unique_keys)
    if not isinstance(files, dict) or "moon.mod" not in files:
        raise ValueError("invalid SOURCE-SHA256.json")
    for name, expected in files.items():
        if not name or ":" in name or "\\" in name or name.startswith("/") or ".." in name.split("/"):
            raise ValueError("invalid snapshot path: " + name)
        path = (root / name).resolve()
        if not path.is_relative_to(root) or path.relative_to(root).as_posix() != name:
            raise ValueError("invalid snapshot path: " + name)
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("snapshot file missing or changed: " + name)
    result = {"source_kind": "snapshot", "source_commit": None,
              "source_manifest_sha256": sha256(raw).hexdigest()}
    if bindings:
        result["source_files_sha256"] = files
    return result


if __name__ == "__main__":
    print(json.dumps(source_identity(Path(__file__).resolve().parents[1])))
