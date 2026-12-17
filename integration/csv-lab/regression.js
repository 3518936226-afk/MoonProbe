// Only fixed, trusted file names and UTF-8 text are written. The adapter is
// copied from the same source as both compiled readers. Untrusted CSV bytes
// become \xNN literals and are never interpolated as MoonBit source text.
function hexByte(x) {
  return x.toString(16).padStart(2,'0');
}
function makeRegression(spec, cuts) {
  const {data, header, cap, expected} = spec;
  const literal=Array.from(data,x=>'\\x'+hexByte(x)).join('');
  const rules=expected ? [
    '  // Hand-written observation for this specific public fixture.',
    '  let whole = observe(data, [])',
    '  let expected_events : Array[String] = '+JSON.stringify(expected.events),
    '  if whole.code != '+JSON.stringify(expected.status)+' || whole.events != expected_events {',
    '    fail("Whole read did not deliver the expected records or terminal status")',
    '  }'
  ] : ['  // No trusted semantic oracle was supplied for this input.'];
  const code=config.adapter+'\n'+[
    '///|',
    'test "CSV records before a terminal status survive short reads" {',
    '  let data = b"'+literal+'"',
    '  let cuts : Array[Int32] = ['+cuts.join(', ')+']',
    '  let csv = @csv.Dialect::csv()',
    '  let dialect = { ..csv, has_header: '+header+', '+(cap?'max_field_bytes: '+cap+', ':'')+'}',
    '  let observe = fn(bytes : Bytes, plan : Array[Int32]) {',
    '    let scheduled : Scheduled = { data: bytes, cuts: plan, }',
    '    read_all(scheduled, 64, dialect, dialect.has_header)',
    '  }',
    '  if @stream.replay(data, cuts, observe) is Some(_) {',
    '    fail("MoonProbe detected a difference at the selected short reads")',
    '  }',
    ...rules,
    '}', ''
  ].join('\n');
  const note=[
    '# MoonProbe · CSV regression',
    '',
    'Unzip in an empty folder outside any existing MoonBit workspace.',
    'With MoonBit RC2 and Node installed, run the following command in the unzipped module.',
    '',
    '    moon test --target js --deny-warn',
    '',
    'The first run needs network access to Mooncakes. The module requests MoonProbe 0.4.1 and mooncsv 0.1.0. Verify resolved versions with moon tree.',
    'This test runs the installed reader. To compare with a local fix, put this module and a compatible mooncsv checkout in the same MoonBit workspace.',
    '',
    'Input length is '+data.length+' bytes. Split offsets are ['+cuts.join(', ')+']. A whole-read comparison is also included.',
    expected ? 'A manual expectation checks records and terminal status for this preset.' :
      'This custom sample checks partition invariance only. Add an independent expected result to catch errors shared by both reads.',
    'This test covers the selected plan only. It does not run the entire search. Use synthetic data before sharing the archive.',
    'The MoonBit file contains the exact bytes as hex escapes. Do not publish confidential examples.',
    '',
    '解压到没有父工作区的空目录，运行上方命令。首次运行需要联网。测试核对指定切点与整段交付的结果。',
    '如需复验候选修复，请将本模块和本地 mooncsv 源码加入同一个 moon.work。失败表示安装的读取器未满足这个测试的约定。',
    '文件包含完整输入。公开前请确认数据可分享。',
    '',
    'https://github.com/3518936226-afk/MoonProbe/tree/v0.4.1/integration/downstream',
    'https://github.com/moonbitstack/mooncsv/pull/1',
    'Adapter source is distributed under Apache-2.0. Input rights remain with the input owner.',
    ''
  ].join('\n');
  return {
    'moon.mod':config.mod,'moon.pkg':config.imports,'partition_test.mbt':code,
    '.moonignore':'*\n','.gitignore':'/_build/\n/.mooncakes/\n',
    'README.md':note,'LICENSE':config.license
  };
}

// Minimal deterministic ZIP writer, stored entries only. One small module,
// no nested archives, no URLs, no general filesystem paths.
function archiveText(files) {
  const enc=new TextEncoder(), chunks=[], directory=[];
  const u16=(a,v)=>a.push(v&255,(v>>>8)&255);
  const u32=(a,v)=>{u16(a,v);u16(a,v>>>16);};
  let count=0, offset=0;
  for(const [key,text] of Object.entries(files)) {
    if(!/^[A-Za-z0-9._-]+$/.test(key)||key==='..'||key==='.') throw Error('invalid name');
    const name=enc.encode('csv-regression/'+key), data=enc.encode(text);
    let crc=-1;
    for(const b of data) {
      crc^=b;
      for(let k=0;k<8;k++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);
    }
    const attrs=[];
    for(const field of [20,2048,0,0,33]) u16(attrs,field);
    for(const field of [~crc,data.length,data.length])u32(attrs,field);
    u16(attrs,name.length);u16(attrs,0);
    const record=[];
    u32(record,0x04034b50);
    record.push(...attrs,...name);
    chunks.push(Uint8Array.from(record),data);
    u32(directory,0x02014b50);
    u16(directory,20);
    directory.push(...attrs);
    u16(directory,0);u16(directory,0);u16(directory,0);
    u32(directory,0);u32(directory,offset);
    directory.push(...name);
    offset+=record.length+data.length;count++;
  }
  const end=[];
  u32(end,0x06054b50);u16(end,0);u16(end,0);u16(end,count);u16(end,count);
  u32(end,directory.length);u32(end,offset);u16(end,0);
  return new Blob([...chunks,Uint8Array.from(directory),Uint8Array.from(end)],{type:'application/zip'});
}
