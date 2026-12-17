"""Read the selected git tree, including case-colliding paths on Windows."""
import io
import json
import subprocess
import sys
import zipfile

repo = sys.argv[1]
ref = sys.argv[2] if len(sys.argv)>2 else "HEAD"
def git(*args):
    return subprocess.check_output(["git", "-C", repo, *args])
commit = git("rev-parse", ref + "^{commit}").strip().decode()
watch = [
    "3518936226-afk/moonprobe", "3518936226-afk/witprobe", "wuhaiting321/moonprobe",
    "trail-it/moonstream", "ZSY2221/json_repair", "moonbitlang/jsonl", "moonbitlang/quickcheck",
    "hhkaikk/moonwitness", "bzhangui/moonapi", "vicTop-cw/mcpconftest",
    "yyqdbngt/moon_contractguard", "mizchi/wit",
]
rows = {}
with zipfile.ZipFile(io.BytesIO(git("archive", "--format=zip", commit))) as archive:
    for filename in archive.namelist():
        if filename.endswith(".index"):
            records = [json.loads(line) for line in archive.read(filename).splitlines() if line.strip()]
            if records:
                last = records[-1]
                rows[last["name"]] = (last,len(records))
chosen = {}
for name in watch:
    if name not in rows:
        chosen[name] = None
        continue
    item, versions = rows[name]
    direct = {other:record["deps"][name] for other,(record,_) in rows.items()
              if not record.get("yanked") and name in (record.get("deps") or {})}
    chosen[name] = {key:item.get(key) for key in ("version","repository","created_at","license","yanked")}
    chosen[name].update(records=versions, directReverse=direct)
print(json.dumps({"source":"https://mooncakes.io/git/index","commit":commit,"modules":len(rows),
                  "lastRecordYanked":sum(bool(r.get("yanked")) for r,n in rows.values()),
                  "selected":chosen},indent=2,ensure_ascii=False))
