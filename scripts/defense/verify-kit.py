"""Read-only, offline checksum and cross-package verification for MoonProbe R6."""
import sys
sys.dont_write_bytecode = True

import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import zipfile

SOURCE = "MoonProbe-Source.zip"
NODE = "MoonProbe-Node.zip"
LIBRARY = "MoonProbe-Library-local.zip"
REVIEW = "MoonStream-Review.zip"
DEMO = "MoonProbe-Demo.html"
REQUIRED = {SOURCE, NODE, LIBRARY, REVIEW, DEMO}
INDEX = "SOURCE-SHA256.json"
LINKS = {
    "review": (REVIEW, "archiveSha256"),
    "trial": (NODE, "archiveSHA256"),
    "guide": (LIBRARY, "archiveSHA256"),
    "defense": (DEMO, "htmlSHA256"),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def regular(path, directory=False):
    attr = path.lstat()
    linked = stat.S_ISLNK(attr.st_mode) or getattr(attr, "st_file_attributes", 0) & 0x400
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    require(not linked and kind(attr.st_mode), f"Unexpected file type or link: {path.name}")
    return path


def safe(name, flat=False):
    parts = name.split("/")
    require(not flat or len(parts) == 1, f"Expected a single filename: {name!r}")
    for part in parts:
        require(re.fullmatch(r"[\w.-][\w .()+-]*", part) and not part.endswith((" ", "."))
                and not re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³]|CONIN\$|CONOUT\$)', part.split('.')[0].rstrip()), f"Unsafe path: {name!r}")


def unique(pairs):
    value = {}
    for key, item in pairs:
        require(key not in value, f"Duplicate JSON key: {key}")
        value[key] = item
    return value


def document(archive, name):
    result = json.loads(archive.read(name), object_pairs_hook=unique)
    require(isinstance(result, dict), f"Invalid JSON object: {name}")
    return result


def checksums(folder):
    results = {}
    seen = {"sha256sums.txt"}
    text = regular(folder / "SHA256SUMS.txt").read_text(encoding="utf-8-sig")
    for line in text.splitlines():
        match = re.fullmatch(r"([a-fA-F0-9]{64}) [ *](.+)", line)
        require(match, "Invalid SHA256SUMS.txt line")
        expected, name = match.groups()
        safe(name, flat=True)
        require(name.casefold() not in seen, f"Duplicate checksum entry: {name}")
        seen.add(name.casefold())
        with regular(folder / name).open("rb") as src:
            digest = hashlib.file_digest(src, "sha256").hexdigest()
        require(digest == expected.lower(), f"SHA-256 mismatch: {name}")
        results[name] = digest
    require(REQUIRED <= results.keys(), "Missing required checksum: " + str(sorted(REQUIRED - results.keys())))
    return results


def validate_zip(archive):
    seen = set()
    for entry in archive.infolist():
        name = entry.filename
        safe(name)
        require(name == entry.orig_filename and not entry.is_dir() and
                not stat.S_ISLNK(entry.external_attr >> 16), f"Unexpected ZIP entry: {name}")
        require(name.casefold() not in seen, f"Duplicate ZIP entry: {name}")
        seen.add(name.casefold())
    bad = archive.testzip()
    require(bad is None, f"ZIP CRC mismatch: {bad}")
    return len(seen)


def node_copy(folder, archive):
    prefix = "MoonProbe-Node"
    files = set(archive.namelist())
    require(files and all(n.startswith(prefix + "/") for n in files), "Unexpected Node archive root")
    directories = {str(p).replace("\\", "/") for n in files for p in Path(n).parents if p != Path(".")}
    actual = set()

    def walk(path):
        regular(path, directory=True)
        relative = path.relative_to(folder).as_posix()
        require(relative in directories, f"Unexpected Node directory: {relative}")
        for child in path.iterdir():
            name = child.relative_to(folder).as_posix()
            if name in directories:
                walk(child)
            else:
                require(name in files, f"Unexpected Node file: {name}")
                require(regular(child).read_bytes() == archive.read(name), f"Node copy mismatch: {name}")
                actual.add(name)

    walk(folder / prefix)
    require(actual == files, "Missing Node files: " + str(sorted(files - actual)))
    return len(actual)


def verify(folder):
    hashes = checksums(folder)
    counts = {}
    for name in sorted(hashes):
        if name.lower().endswith(".zip"):
            with zipfile.ZipFile(folder / name) as archive:
                counts[name] = validate_zip(archive)
                if name == NODE:
                    node_count = node_copy(folder, archive)
    with zipfile.ZipFile(folder / SOURCE) as archive:
        index = document(archive, INDEX)
        require(set(index) == set(archive.namelist()) - {INDEX}, "Source manifest coverage mismatch")
        for name, expected in index.items():
            require(hashlib.sha256(archive.read(name)).hexdigest() == expected,
                    f"Source SHA-256 mismatch: {name}")
        for label, (file, field) in LINKS.items():
            report = document(archive, f"evidence/december/round6/{label}.json")
            require(report.get("status") == "PASS" and report.get(field) == hashes[file],
                    f"Evidence mismatch: {label}.json -> {file}")
            if label in ("trial", "guide"):
                require(report.get("archiveBytes") == (folder / file).stat().st_size,
                        f"Evidence size mismatch: {file}")
            if label == "guide":
                require(report.get("archiveEntries") == counts[file], "Library entry count mismatch")
        listing = document(archive, "evidence/december/round6/defense.json")["exports"]
        require({x["name"] for x in listing} == {"moonstream", "repair", "ab"} and len(listing)==3,
                "Incomplete browser records")
        for row in listing:
            name = row["name"] + "-witness.json"
            data = regular(regular(folder / "downloads", directory=True) / name).read_bytes()
            require(hashlib.sha256(data).hexdigest() == row["sha256"] and len(data) == row["bytes"]
                    and data == archive.read("scripts/defense/downloads/" + name), "Download mismatch: " + name)
        for script in ("verify-kit.py", "replay-download.mjs"):
            require(regular(folder / script).read_bytes() == archive.read("scripts/defense/" + script),
                    "Kit script mismatch: " + script)
    return {"status": "PASS", "downloads":len(listing), "files": len(hashes), "archives": len(counts),
            "crcEntries": sum(counts.values()), "sourceFiles": len(index),
            "evidenceLinks": len(LINKS), "nodeFiles": node_count}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=Path(__file__).resolve().parent)
    try:
        result = verify(parser.parse_args().folder.resolve(strict=True))
    except Exception as error:
        result = {"status": "FAIL", "error": str(error)}
    print(json.dumps(result, separators=(",", ":")))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

