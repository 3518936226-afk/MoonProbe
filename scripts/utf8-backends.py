"""Compare JS, wasm-gc and wasm text_chunks against utf8-oracle.mjs records."""
import argparse
import sys
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]
# Embedded Python may omit the entry script's own directory from sys.path.
sys.path.insert(0, str(ROOT/"scripts"))
from moonprobe_env import use_sdk

TARGETS = ['js', 'wasm-gc', 'wasm']
PKG = '''import {
  "3518936226-afk/moonprobe/stream",
  "moonbitlang/core/json",
  "moonbitlang/core/encoding/base64",
  "moonbitlang/core/encoding/utf8",
}

pkgtype(kind: "executable")
'''

# Keep expected outputs out of the compiler and the consumer. Base64 frames the
# raw inputs and the individual UTF-8 deltas without console or BOM conversions.
MAIN = r'''///|
fn process(raw : String) -> Unit raise {
  let rows : Array[(String, Array[Double])] = @json.from_json(@json.parse(raw))
  for row in rows {
    let data = @base64.decode(row.0)
    // A fractional JS offset cannot enter the typed Int32 API.
    if row.1.any(x => x.floor() != x || x.abs() > 2147483647.0) {
      println("offset_type")
      continue
    }
    let cuts = row.1.map(x => x.to_int())
    let parts = @stream.text_chunks(data, cuts) catch {
      @stream.Invalid(_) => {
        println("invalid")
        continue
      }
      _ => abort("unexpected stream error")
    }
    println(@json.to_json(parts.map(s => @base64.encode(@utf8.encode(s)))).stringify())
  }
}

///|
fn main {
  let input =
    #|__INPUT__
  process(input) catch { _ => abort("invalid generated corpus") }
}
'''


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf8')


def corpus(path):
    oracle = json.loads(path.read_bytes())
    require(oracle['status'] == 'PASS' and oracle['reference'] == 'TextDecoder'
            and oracle['options'] == {'fatal': True, 'ignoreBOM': True}, 'wrong reference')
    rows = oracle['records']
    sha = digest(compact(rows).encode())
    require(sha == oracle['recordsSha256'], 'oracle record digest mismatch')
    inputs = []
    expected = []
    counts = {'valid': 0, 'invalid': 0, 'badCuts': 0, 'fractionalCuts': 0}
    for i, row in enumerate(rows):
        data = bytes.fromhex(row['hex'])
        cuts = row['cuts']
        require(row['expected'] == row['actual'], f'JS evidence mismatch at {i}')
        inputs.append([base64.b64encode(data).decode('ascii'), cuts])
        if row['group'] == 'invalidOffsets':
            require(row['expected'] == 'RangeError', f'bad cut observation at {i}')
            counts['badCuts'] += 1
            fractional = any(type(k) is not int for k in cuts)
            counts['fractionalCuts'] += fractional
            expected.append('offset_type' if fractional else 'invalid')
        elif row['expected'] == 'RangeError':
            counts['invalid'] += 1
            expected.append('invalid')
        else:
            parts = row['expected']
            require(len(parts) == 1 + len(cuts) and ''.join(parts).encode() == data,
                    f'corrupt valid record at {i}')
            counts['valid'] += 1
            expected.append([base64.b64encode(s.encode()).decode('ascii') for s in parts])
    require(counts == {'valid': 556, 'invalid': 713, 'badCuts': 8, 'fractionalCuts': 1},
            f'changed corpus: {counts}')
    return rows, sha, counts, inputs, expected


def workspace(out, inputs):
    source = out / 'source'
    source.mkdir()
    shutil.copy2(ROOT / 'moon.mod', source)
    for name in ('engine', 'stream'):
        shutil.copytree(ROOT / name, source / name)
    app = out / 'consumer'
    app.mkdir()
    (out / 'moon.work').write_text('members = ["./source", "./consumer"]\n', encoding='utf8')
    version = re.search(r'(?m)^version\s*=\s*"([^"]+)"',
                        (source / 'moon.mod').read_text(encoding='utf8'))[1]
    (app / 'moon.mod').write_text('name = "review/text_chunks"\nversion = "0.1.0"\n'
                                  'import { "3518936226-afk/moonprobe@' + version + '", }\n',
                                  encoding='utf8')
    (app / 'moon.pkg').write_text(PKG, encoding='utf8')
    (app / 'main.mbt').write_text(MAIN.replace('__INPUT__', compact(inputs)), encoding='utf8')


def run_target(out, target, rows, expected):
    cmd = ['moon', 'run', 'consumer', '--target', target, '--deny-warn']
    run = subprocess.run(cmd, cwd=out, capture_output=True, timeout=90)
    (out / (target + '.log')).write_bytes(run.stderr)
    (out / (target + '.txt')).write_bytes(run.stdout)
    require(run.returncode == 0, f'{target} failed: {run.stderr.decode("utf8","replace")[-1200:]}')
    lines = run.stdout.decode('ascii').splitlines()
    require(len(lines) == len(rows), f'{target}: {len(lines)}/{len(rows)} outputs')
    for i, (line, want) in enumerate(zip(lines, expected)):
        actual = line if line in ('offset_type', 'invalid') else json.loads(line)
        if actual != want:
            save(out / 'failure.json', {'target': target, 'index': i, 'row': rows[i],
                                        'expectedBase64': want, 'actualBase64': actual})
            raise ValueError(f'{target}: mismatch at record {i}')
    return {'matched': len(lines), 'sha256': digest(('\n'.join(lines) + '\n').encode())}


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument('--input', required=True, type=Path)
    cli.add_argument('--out', required=True, type=Path)
    args = cli.parse_args()
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    tmp = out / 'tmp'
    tmp.mkdir()
    os.environ.update(TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp),
                      NODE_COMPILE_CACHE=str(tmp / 'node'), PYTHONDONTWRITEBYTECODE='1')
    rows, sha, counts, inputs, expected = corpus(args.input)
    workspace(out, inputs)
    backends = {t: run_target(out, t, rows, expected) for t in TARGETS}
    result = {'status': 'PASS', 'records': len(rows), 'recordsSha256': sha,
              'corePerBackend': len(rows) - counts['fractionalCuts'], **counts,
              'targets': TARGETS, 'backends': backends}
    save(out / 'utf8-backends.json', result)
    print(compact(result))


if __name__ == '__main__':
    use_sdk(ROOT)
    main()
