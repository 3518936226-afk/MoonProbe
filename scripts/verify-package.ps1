param([string]$OutDir='')
. "$PSScriptRoot\env.ps1"
if (!$OutDir) { $OutDir="$ProjectRoot\work\package-$([DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfff'))" }
if (Test-Path -LiteralPath $OutDir) { throw 'Package evidence directory must be new' }
New-Item -ItemType Directory -Path $OutDir | Out-Null
Push-Location $ProjectRoot
try {
  & $Moon check --target wasm-gc --deny-warn
  if ($LASTEXITCODE) { throw 'Portable check failed' }
  & $Moon test engine stream --target wasm-gc
  if ($LASTEXITCODE) { throw 'Portable tests failed' }
  & $Moon package --list | Set-Content "$OutDir\package-list.log" -Encoding utf8
  if ($LASTEXITCODE) { throw 'Package creation failed' }
  $manifest=Get-Content "$ProjectRoot\moon.mod" -Raw
  $version=[regex]::Match($manifest,'(?m)^version\s*=\s*"([^"]+)"').Groups[1].Value
  if (!$version) { throw 'Missing module version' }
  $archive="$ProjectRoot\_build\publish\3518936226-afk-moonprobe-$version.zip"
  $zip=[IO.Compression.ZipFile]::OpenRead($archive)
  try {
    $names=@($zip.Entries | ForEach-Object { $_.FullName.Replace('\','/') })
    if ($names | Where-Object { $_ -match '(^|/)(toolchain|work|\.git|\.mooncakes|cmd|scripts|integration|fixtures|evidence)/|credentials\.json|\.(exe|zip|bundle)$' }) {
      throw 'Forbidden runtime, private or development-only files in package'
    }
    foreach ($required in @('moon.mod','LICENSE','README.md','stream/README.md','engine/README.md','README.mooncakes.md','engine/moon.pkg','engine/json_input.mbt','stream/moon.pkg','examples/stream/main.mbt','examples/reference/main.mbt','examples/library/main.mbt')) {
      if ($required -notin $names) { throw "Missing package file: $required" }
    }
    $names | Set-Content "$OutDir\entries.txt" -Encoding utf8
  } finally { $zip.Dispose() }
  $source="$OutDir\unpacked"
  Expand-Archive -LiteralPath $archive -DestinationPath $source
  Push-Location $source
  try {
    & $Moon check --target wasm-gc --deny-warn
    if ($LASTEXITCODE) { throw 'Unpacked package check failed' }
    & $Moon test engine stream --target wasm-gc
    if ($LASTEXITCODE) { throw 'Unpacked tests failed' }
    $sample=& $Moon run examples/library --target wasm-gc
    if ($LASTEXITCODE -or ($sample -join "`n").Trim() -ne '{"failed":0,"passed":16}') { throw 'Unpacked example failed' }
    $reference=& $Moon run examples/reference --target wasm-gc --deny-warn --frozen
    if ($LASTEXITCODE -or $reference[-1] -ne 'Replay FAIL before, PASS after') { throw 'Unpacked reference example failed' }
    $reference | Set-Content "$OutDir\reference.log" -Encoding utf8
    $sample | Set-Content "$OutDir\example.log" -Encoding utf8
  } finally { Pop-Location }
  Get-FileHash -Algorithm SHA256 -LiteralPath $archive | Format-List | Out-File "$OutDir\archive-sha256.txt"
  Write-Output "PACKAGE VERIFICATION PASSED: $OutDir"
} finally { Pop-Location }
