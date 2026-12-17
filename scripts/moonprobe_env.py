"""Resolve the SDK consistently for direct Python entry points."""
import os
from pathlib import Path
import shutil


def use_sdk(root):
    # Prefer a caller-selected toolchain. Never silently substitute another
    # installation for a misspelled or incomplete MOON_HOME.
    chosen = os.environ.get("MOON_HOME")
    home = Path(chosen).resolve() if chosen else root/"toolchain"
    binary = home/"bin"/("moon.exe" if os.name == "nt" else "moon")
    if binary.is_file():
        os.environ["MOON_HOME"] = str(home)
        os.environ["PATH"] = str(binary.parent)+os.pathsep+os.environ.get("PATH","")
    elif chosen:
        raise SystemExit("MOON_HOME does not contain "+str(binary))
    else:
        on_path = shutil.which("moon")
        if not on_path:
            raise SystemExit("MoonBit SDK not found. See docs/VERIFICATION.md or set MOON_HOME.")
        os.environ["MOON_HOME"] = str(Path(on_path).resolve().parents[1])
    os.environ.setdefault("MOON_NO_TELEMETRY","1")
