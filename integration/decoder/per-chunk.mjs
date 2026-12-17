// Intentionally broken control. A new decoder forgets pending UTF-8 bytes.
export function observe(bytes,cuts) {
  let start=0, value='';
  for (const end of [...cuts,bytes.length]) {
    value+=new TextDecoder().decode(bytes.subarray(start,end));
    start=end;
  }
  return {code:'OK',value,events:[]};
}
