// Keep one decoder per run. The last call flushes any pending bytes.
export function observe(bytes,cuts) {
  const decoder=new TextDecoder();
  let start=0, value='';
  for (const end of cuts) {
    value+=decoder.decode(bytes.subarray(start,end),{stream:true});
    start=end;
  }
  value+=decoder.decode(bytes.subarray(start));
  return {code:'OK',value,events:[]};
}
