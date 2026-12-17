"""Build the local, disconnected defence demo from a verified Node trial."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from offline_runtime import render

def require(ok,msg):
    if not ok:
        raise RuntimeError(msg)

def inline(capsule,dest):
    manifest=json.loads((capsule/'manifest.json').read_bytes())
    for name,value in manifest['files'].items():
        f=(capsule/name).resolve()
        require(f.is_relative_to(capsule) and hashlib.sha256(f.read_bytes()).hexdigest()==value,name)
    def text(name):
        return (capsule/name).read_text(encoding='utf8')
    # The output of the pinned ES module build has one final, named export list.
    compiled,token,table=text('compiled/bridge.mjs').rpartition('\nexport {')
    require(token and table.rstrip().rstrip(';').endswith('}'),'unsupported bridge format')
    fields=[]
    for entry in table.rstrip().rstrip(';').rstrip()[:-1].split(','):
        name,_,alias=entry.strip().partition(' as ')
        require(re.fullmatch(r'[\w$]+',name) and re.fullmatch(r'[\w$]+',alias or name),'bridge name')
        fields.append((alias or name)+':'+name)
    wrapper=text('stream-probe.mjs')
    entry="import * as core from './compiled/bridge.mjs';"
    require(wrapper.count(entry)==1,'unsupported wrapper format')
    wrapper=wrapper.replace(entry,'').replace('export async function ','async function ').replace('export function ','function ')
    lib="(function(){'use strict';\nconst core=(()=>{\n"+compiled+'\nreturn {'+','.join(fields)+'};})();\n'+wrapper+'\nglobalThis.MoonProbe={compare,exactBudget,verifyComparison};})();'
    notices=['仅供离线复验。MoonStream 的未完成预览差异属于本地发现，候选修复尚未提交上游。候选程序构建时嵌入对应原始见证。RepairStream 的历史修复来自上游，两个后续版本回放本次运行的记录。第三个例子为合成观察器。\n\n浏览器适配将 MoonBit 编译程序放入独立作用域，使用局部输出捕获和环境变量接口。JS 桥的导入导出转为局部绑定。没有修改解析算法。']
    for f in sorted((capsule/'LICENSES').iterdir()):
        notices.append(f.name+'\n\n'+f.read_text(encoding='utf8'))
    ref=ROOT/'scripts/defense'
    ui=(ref/'demo.js').read_text(encoding='utf8').replace('/*NOTICES*/',json.dumps('\n\n'.join(notices),ensure_ascii=True).replace('<','\\u003c'))
    page=(ref/'demo.html').read_text(encoding='utf8')
    for tag,src in [('RUNTIME',render(capsule)),('LIB',lib),('UI',ui)]:
        require(not re.search(r'</?script\b|<!--|\x00',src,re.I),tag+' invalid script delimiter')
        require(page.count('/*'+tag+'*/')==1,tag)
        page=page.replace('/*'+tag+'*/',src)
    require(not re.search(r'(?i)[a-z]:[\\/]+users[\\/]|<script[^>]+src=|<link\b',page),'unexpected local paths or external asset')
    dest.parent.mkdir(parents=True,exist_ok=True)
    raw=page.encode()
    with dest.open('xb') as stream:
        stream.write(raw)
    print(json.dumps(dict(status='PASS',bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest(),
                           runtimePrograms=5,licences=len(notices)-1)))
if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--capsule',type=Path,required=True)
    ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    inline(args.capsule.resolve(),args.out.resolve())

