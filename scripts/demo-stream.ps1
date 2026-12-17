param([switch]$Offline,[switch]$Preview,[string]$Python='python')
$ErrorActionPreference='Stop'
$root = Split-Path $PSScriptRoot -Parent
Push-Location $root
try {
  $cache = Join-Path $root 'work/stream-cache'
  $env:TEMP=$env:TMP=$env:TMPDIR=Join-Path $root 'work/tmp'
  $env:NODE_COMPILE_CACHE=Join-Path $cache 'node'
  $env:PYTHONDONTWRITEBYTECODE='1'
  New-Item -ItemType Directory -Force $env:TEMP,$cache | Out-Null
  if (!$env:MOON_HOME -and (Test-Path "$root/toolchain/bin/moon.exe")) { $env:MOON_HOME="$root/toolchain" }
  if ($env:MOON_HOME) { $env:PATH="$env:MOON_HOME/bin;$env:PATH" }
  if ((& node --version) -ne 'v24.20.0') { throw '需要 Node.js 24.20.0' }
  Write-Host 'MoonProbe   流式解析回归演示   |   本地开发版'
  & moon build cmd/streambridge --target js --release --deny-warn
  if ($LASTEXITCODE) { throw 'MoonBit 构建失败' }
  if ($Preview) {
    Write-Host ''
    Write-Host 'MoonStream    完整文档通过，前缀预览有差异' -ForegroundColor Cyan
    $evidence = Join-Path $root ('work/preview-'+[guid]::NewGuid().ToString('N'))
    $line = & $Python -B scripts/preview-lab.py --demo --out $evidence
    if ($LASTEXITCODE) { throw '前缀实验失败。请检查已锁定的 MoonStream 缓存与工具链。' }
    $case = $line | ConvertFrom-Json
    Write-Host ('完整文档     "{0}"，含整段共 {1} 个方案均通过' -f 'a\u1234',(1+$case.completeNonempty))
    Write-Host ('中途结束     从完整文档自动搜索，第 {0} 个方案发现差异' -f $case.scan.checked)
    Write-Host ('缩小反例     22 61 5C，切点 [{0}]，两边都报告 Incomplete' -f $case.witness.cuts[0])
    Write-Host '整段输入     预览为 Missing'
    Write-Host '分块输入     预览为 IncompleteString(a)'
    Write-Host '结论范围     固定上游版本的未完成前缀差异，尚未经维护者确认。'
    Write-Host "证据         $evidence\preview.json"
  }
  Write-Host ''
  Write-Host 'Vercel AI     重放上游已修复的 Unicode 转义问题' -ForegroundColor Cyan
  if (!$Offline) {
    & node integration/vercel/prepare.mjs "$cache/vercel"
    if ($LASTEXITCODE) { throw '上游文件校验失败' }
  }
  $file = Join-Path $root ("work/witness-"+[guid]::NewGuid().ToString("N")+".json")
  $line = & node scripts/stream-demo.mjs "$cache/vercel" $file
  if ($LASTEXITCODE) { throw '历史案例复验失败' }
  $r = $line | ConvertFrom-Json
  Write-Host ('原始输入     {0} 字节，{1} 个切点' -f $r.originalBytes,$r.originalCuts)
  Write-Host ('缩小反例     {0}，仅在第 {1} 字节后切分' -f $r.reduced,$r.cuts[0])
  Write-Host ('修复前       {0}，已复现历史问题' -f $r.oldReplay)
  Write-Host ('修复后       {0}，含整段共 {1} 种分片通过' -f $r.newReplay,$r.newPartitions)
  Write-Host "证据         $file"
  Write-Host ''
  Write-Host 'Node.js       默认解码器在特定切点丢失文本中的 U+FEFF' -ForegroundColor Cyan
  $line = & node integration/decoder/node-regression.mjs
  if ($LASTEXITCODE) { throw '当前运行时与锁定的复现实验结果不符' }
  $bom = $line | ConvertFrom-Json
  Write-Host ('运行环境     {0}，输入 E2 82 AC EF BB BF，首个失败切点 [{1}]' -f $bom.node,$bom.witness.cuts[0])
  Write-Host ('默认设置     {0}/{1} 种分片丢失 U+FEFF' -f $bom.defaultFailures,$bom.partitions)
  Write-Host ('保留 BOM     {0}/{1} 种失败。此设置同时会保留真正的文件头。' -f $bom.preserveFailures,$bom.partitions)
  Write-Host ''
  Write-Host '演示断言全部通过。历史故障和人工注入的结果请分开解读。' -ForegroundColor Green
} finally {Pop-Location}
