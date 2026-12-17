"""Exercise only the fixed regression modules generated during a local build."""
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess as sp
import sys
import zipfile

HERE = Path(__file__).resolve().parent
FILES = {'moon.mod','moon.pkg','README.md','LICENSE','.gitignore','.moonignore','partition_test.mbt'}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def generate(work):
    # Same writer and configuration as the inline lab. Use the ten public
    # examples and an input that would break naive source interpolation.
    runner = """import fs from 'node:fs';
const config=JSON.parse(fs.readFileSync('config.json','utf8'));
const extra={id:'custom',header:false,cap:0,hex:Buffer.from('</script><svg onload=alert(1)>\\n雪').toString('hex')};
for (const row of [...config.inputs,extra]){
  const data=Uint8Array.from(Buffer.from(row.hex,'hex'));
  const cuts=row.id==='reduced'?[3]:Array.from({length:data.length-1},(_,i)=>i+1);
  const blob=archiveText(makeRegression({...row,data},cuts));
  fs.writeFileSync(row.id+'.zip',new Uint8Array(await blob.arrayBuffer()),{flag:'wx'});
}
"""
    js=(HERE/'regression.js').read_text(encoding='utf8')+'\n'+runner
    sp.run(['node','--input-type=module','-'],input=js.encode(),cwd=work,check=True,timeout=60)


def check(work, targets):
    work=work.resolve()
    out=work/'regressions'
    out.mkdir()
    generate(work)
    archives=sorted(work.glob('*.zip'))
    require(len(archives)==11,'unexpected fixture count')
    report={'archives':{},'targets':targets,'versions':{}}
    for version in ('csv','candidate'):
        src=work/'verified'/'sources'
        workspace=out/version
        workspace.mkdir()
        modules=['probe','mooncsv','moonknob','moonvar']
        for pkg in modules:
            shutil.copytree(src/(version if pkg=='mooncsv' else pkg),workspace/pkg)
        members=modules+['selected']
        (workspace/'moon.work').write_bytes(('members = '+json.dumps(members)+'\n').encode())
        dest=workspace/'selected'
        dest.mkdir()
        results={}
        for archive in archives:
            case=archive.stem
            raw=archive.read_bytes()
            report['archives'][case]=hashlib.sha256(raw).hexdigest()
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                names={'csv-regression/'+f for f in FILES}
                require(set(z.namelist())==names and len(z.namelist())==len(names) and not z.testzip(),
                        'unexpected archive layout')
                for f in FILES:
                    (dest/f).write_bytes(z.read('csv-regression/'+f))
            red=version=='csv' and case in ('quote','reduced','two','arity','limit','header')
            for target in targets:
                cmd=['moon','test','selected','--target',target,'--deny-warn','--frozen']
                p=sp.run(cmd,cwd=workspace,capture_output=True,timeout=150)
                log=p.stdout+p.stderr
                (workspace/(case+'-'+target+'.log')).write_bytes(log)
                reason=b'Whole read did not deliver' if case=='header' else b'MoonProbe detected'
                if red:
                    ok=p.returncode!=0 and b'Total tests: 1, passed: 0, failed: 1.' in log and reason in log
                else:
                    ok=p.returncode==0 and b'Total tests: 1, passed: 1, failed: 0.' in log
                require(ok, f'{version} {case} {target}\n'+log.decode('utf8','replace')[-720:])
            results[case]='EXPECTED_DIFFERENCE' if red else 'PASS'
        report['versions'][version]=results
    report['status']='PASS'
    (work/'regressions.json').write_bytes((json.dumps(report,sort_keys=True,indent=2)+'\n').encode())
    print('Verified 11 standalone test archives on both readers:',targets)


if __name__=='__main__':
    check(Path(sys.argv[1]),sys.argv[2:] or ['js'])
