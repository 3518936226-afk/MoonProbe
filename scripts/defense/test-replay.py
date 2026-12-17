"""Cross-check real browser downloads and editable examples with the offline Node trial."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent


def check(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--capsule', type=Path, required=True)
    cli.add_argument('--out', type=Path, required=True)
    args = cli.parse_args()
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    trial = root/'MoonProbe-Node'
    shutil.copytree(args.capsule.resolve(), trial)
    shutil.copyfile(HERE/'replay-download.mjs', root/'replay-download.mjs')
    shutil.copytree(HERE/'downloads', root/'downloads')
    proof = json.loads((HERE.parents[1]/'evidence/december/round6/defense.json').read_bytes())
    files = []
    for row in proof['exports']:
        path = root/'downloads'/(row['name']+'-witness.json')
        check(sha256(path.read_bytes()).hexdigest()==row['sha256'], 'browser sample changed')
        files.append(path)
    check(len(files)==3, 'incomplete download group')

    def replay(names, good, bad):
        result = subprocess.run(['node', 'replay-download.mjs', *names], cwd=root,
                                capture_output=True, timeout=120)
        check(result.returncode==(2 if bad else 0), 'unexpected replay status')
        stdout = result.stdout.splitlines()[:-1]
        stderr = result.stderr.splitlines()
        check(len(stdout)==good and len(stderr)==bad, 'incomplete replay')
        check(all(json.loads(line)['verified'] is True for line in stdout), 'missing positive result')
        check(all(json.loads(line)['verified'] is False for line in stderr), 'missing negative result')

    replay(['--samples'],3,0)
    rows = root/'editable'
    subprocess.run(['node', HERE/'test-editable.mjs', trial, rows], check=True, timeout=150)
    replay(sorted(rows.glob('sample-*.json')),60,0)
    damaged = []
    for n, example in enumerate(files):
        record = json.loads(example.read_bytes())
        record['cuts'] = [0]
        destination = root/f'bad-{n}.json'
        destination.write_text(json.dumps(record,separators=(',',':')),encoding='utf8')
        damaged.append(destination)
    for n, text in enumerate(('[]','{"format":2,','null','{"format":1,"format":2}'," "*8193,'{"status":"PASS"}')):
        destination = root/f'malformed-{n}.json'
        destination.write_text(text, encoding='utf8')
        damaged.append(destination)
    replay([files[0], *damaged, root/'missing.json', rows, *files[1:]],3,11)
    result = dict(status='PASS', browserFiles=3, generatedFiles=60, mixedValid=3, mixedInvalid=11,
                  editable=json.loads((rows/'summary.json').read_bytes()))
    (root/'cross-replay.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf8')
    print(json.dumps(result))


if __name__=='__main__':
    main()
