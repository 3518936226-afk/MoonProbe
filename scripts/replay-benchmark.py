"""Reconstruct two pinned performance experiments from an extracted source ZIP."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from moonprobe_env import use_sdk

PROOF = ROOT/'evidence/december/round6'
FIXTURE = ROOT/'integration/reducer-benchmark'
DRIVER = 'scripts/reference-performance.mjs'


def read(p):
    return json.loads(p.read_bytes())


def sha(data):
    return sha256(data).hexdigest()


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def restore(data, change, name):
    need(sha(data)==change['source'], 'wrong snapshot '+name)
    lines = data.decode().splitlines(keepends=True)
    for first,last,text in reversed(change['edits']):
        need(0<=first<=last<=len(lines), 'invalid bounds '+name)
        lines[first:last]=[text]
    result=''.join(lines).encode()
    need(sha(result)==change['expected'], 'historical reconstruction '+name)
    return result


def prepare(mode,out):
    out.mkdir(parents=True,exist_ok=False)
    changes=read(FIXTURE/'changes.json')[mode]
    if mode=='round5':
        previous = ROOT/'integration/reference-oracle'
        for name,info in read(previous/'revisions.json')['masks'].items():
            actual=read(previous/'history.json')['masks'][Path(name).stem]
            changes['stream/'+name]=dict(source=info['source'],edits=info['replace'],expected=actual)
    old,new = ('r5','r6') if mode=='round5' else ('base','demand')
    first=PROOF/(mode+'-a')
    reference=read(first/'sources.json')['source']
    expected=read(first/'performance.json')['sourceSHA256']
    originals = read(PROOF.parent/'preserved-inputs.json')['files']
    for label in (old,new):
        for name,digest in reference[label].items():
            source=(ROOT/name).resolve()
            dest=(out/label/name).resolve()
            need(source.is_relative_to(ROOT) and dest.is_relative_to(out/label),'invalid source path')
            data = originals[name].encode() if name in originals else source.read_bytes().replace(b'\r\n',b'\n')
            # Both reducers use the original bridge for the round 5 contrast.
            if name in changes and (label==old or not name.startswith('stream/')):
                data=restore(data,changes[name],name)
            need(sha(data)==digest,'production input '+name)
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_bytes(data)
    data=(ROOT/DRIVER).read_bytes().replace(b'\r\n',b'\n')
    if mode=='prefix':
        data=restore(data,changes[DRIVER],DRIVER)
    need(sha(data)==expected,'benchmark driver')
    script=out/'benchmark.mjs'
    script.write_bytes(data)
    return script,out/old,out/new


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['round5','prefix'])
    parser.add_argument('--out',type=Path,required=True,help='a fresh working directory')
    parser.add_argument('--prepare-only',action='store_true',help='verify both inputs without timing')
    parser.add_argument('--reverse',action='store_true')
    options=parser.parse_args()
    out=options.out.resolve()
    script,left,right=prepare(options.mode,out)
    if options.prepare_only:
        print('Verified both inputs and the driver for',options.mode)
        return
    use_sdk(ROOT)
    trial=out/'run'
    subprocess.run(['node',script,'--before',left,'--after',right,'--out',trial,
                    *(['--reverse'] if options.reverse else [])],check=True)
    expected=PROOF/(options.mode+('-b' if options.reverse else '-a'))
    for name in ('sources.json','quality.json'):
        need(read(trial/name)==read(expected/name),'version or callback drift '+name)


if __name__=='__main__':
    main()

