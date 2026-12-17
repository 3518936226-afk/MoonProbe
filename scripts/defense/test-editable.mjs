import { pathToFileURL } from 'node:url';
import { mkdirSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { isDeepStrictEqual as equal } from 'node:util';
import { writeFileSync } from 'node:fs';
const [trial,dir]=process.argv.slice(2);
const {compare,verifyComparison,exactBudget}=await import(pathToFileURL(resolve(trial,'stream-probe.mjs')));
mkdirSync(dir);
const expected=()=>({code:'OK',events:[],value:''});
const spec={id:'ab/1',expected,domain:()=>true};
const bad=(data,cuts)=>({...expected(),code:cuts.length&&Buffer.from(data).includes('AB')?'LOST':'OK'});
// All binary inputs and nonempty cut sets through length six. For lengths seven
// and eight take deterministic strides of 13 and 17. Skip non-failing words.
let total=0, count=0, errors=0, limited=0, cases=0, long=0;
for(let n=2;n<=8;n++){
  for(let w=1;w<(1<<n);w+=n>6?13:1){
    const word=w.toString(2).padStart(n,'0').replaceAll('0','A').replaceAll('1','B');
    if(!word.includes('AB'))continue;
    const bytes=Buffer.from(word);
    for(let i=1;i<(1<<(n-1));i+=n>6?17:1){
      const cuts=Array.from({length:n-1},(_,j)=>j+1).filter(j=>i&(1<<(j-1)));
      const k=exactBudget(bytes,spec,{cuts});
      cases++;
      for(const b of new Set([0,1,2,3,7,11,12,128,k-1,k,4096])){
        const r=compare(bytes,bad,spec,{cuts,shrink:b});
        const again=compare(bytes,bad,spec,{cuts,shrink:r.minimal?k:r.attempts});
        total++;
        if(!r.minimal)limited++;
        if(!equal(r,again)||r.status!=='FAIL'||verifyComparison(JSON.stringify(r),bad,spec).status!=='FAIL'||verifyComparison(JSON.stringify(r),expected,spec).status!=='PASS'){
          errors++;
          if(errors<=3) console.log({word,cuts,k,b,attempts:r.attempts,hit:r.budgetHit,again:again.budgetHit,min:r.minimal});
        }
        if((total%631===1&&count<40)||(n===8&&long<20)){
          if(n===8)long++;
          writeFileSync(join(dir,'sample-'+(++count)+'.json'),JSON.stringify(r)+'\n');
        }
      }
    }
  }
}
const meta={total,cases,limited,errors,count};
console.log(meta);
writeFileSync(join(dir,'summary.json'),JSON.stringify(meta));
if(errors||total!==26790||cases!==2439||limited!==19852||count!==60)process.exitCode=1;
