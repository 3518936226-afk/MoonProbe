"""Run with python -B scripts/test-source-identity.py in a checkout or export."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from source_identity import source_identity


class SourceTests(unittest.TestCase):
    def test_project(self):
        info = source_identity(ROOT, bindings=True)
        files = info["source_files_sha256"]
        self.assertIn("scripts/source_identity.py", files)
        self.assertFalse(any(p.startswith(("work/", "_build/")) for p in files))
        if (ROOT / ".git").exists():
            self.assertEqual(info["source_kind"], "git")
            head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT)
            self.assertEqual(info["source_commit"], head.decode().strip())
        else:
            self.assertEqual(info["source_kind"], "snapshot")
            self.assertIsNone(info["source_commit"])

    def test_nested_export(self):
        work = ROOT / "work"
        work.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=work) as directory, \
                patch("subprocess.check_output", side_effect=AssertionError("unexpected Git lookup")):
            base = Path(directory)
            with self.assertRaises(ValueError):
                source_identity(base)
            index = base / "SOURCE-SHA256.json"
            module = base / "moon.mod"
            module.write_bytes(b"module\r\n")
            (base / "output.log").write_text("unrelated")
            files = {"moon.mod": sha256(module.read_bytes()).hexdigest()}
            index.write_bytes(json.dumps(files).encode())
            self.assertEqual(source_identity(base, bindings=True), {
                "source_kind": "snapshot", "source_commit": None,
                "source_manifest_sha256": sha256(index.read_bytes()).hexdigest(),
                "source_files_sha256": files,
            })
            module.write_bytes(b"module\n")
            with self.assertRaisesRegex(ValueError, "moon.mod"):
                source_identity(base)
            for bad in ("{}", '{"moon.mod":"a","moon.mod":"b"}',
                        '{"../moon.mod":"a","moon.mod":"b"}'):
                index.write_text(bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    source_identity(base)


if __name__ == "__main__":
    unittest.main()
