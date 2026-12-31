# Windows / MinGW: exercise the same black-box stream tests with the
# synchronous runtime subset used by the existing native CLI harness.
. "$PSScriptRoot\env.ps1"
Push-Location $ProjectRoot
try {
  $logDir = Join-Path $ProjectRoot 'work\logs'
  New-Item -ItemType Directory -Force -Path $logDir | Out-Null
  & "$PSScriptRoot\build-native.ps1" -StreamTest | Set-Content -LiteralPath "$logDir\stream-build.log" -Encoding utf8
  if ($LASTEXITCODE -ne 0) { throw "Native stream build exited $LASTEXITCODE" }

  $path = '_build\native\release\test\stream\__blackbox_test_info.json'
  $metadata = Get-Content -LiteralPath $path -Encoding utf8 -Raw | ConvertFrom-Json
  $expected = [System.Collections.Generic.HashSet[string]]::new()
  $selectors = @()
  foreach ($file in $metadata.tests.PSObject.Properties) {
    $count = $file.Value.Count
    if ($count -eq 0) { continue }
    $selectors += "$($file.Name):0-$count"
    foreach ($entry in $file.Value) {
      if (!$expected.Add("$($file.Name):$($entry.index)")) { throw "Duplicate test in $path" }
    }
  }
  if ($expected.Count -lt 22) { throw "Expected at least 22 tests, found $($expected.Count)" }

  $output = & "$ProjectRoot\work\stream-tests.exe" ($selectors -join '/') 2>&1 | ForEach-Object { "$_" }
  $driverExit = $LASTEXITCODE
  $output | Set-Content -LiteralPath "$logDir\stream-tests.log" -Encoding utf8
  $passed = 0
  $failed = 0
  foreach ($line in $output) {
    if ($line -notlike '{*') { continue }
    $event = $line | ConvertFrom-Json
    if ($event.type -ne 'result') { continue }
    $key = "$($event.file):$($event.index)"
    if (!$expected.Remove($key)) { throw "Unexpected or repeated test result $key" }
    if ($event.outcome -eq 'return' -and $event.message -is [string] -and $event.message.Length -eq 0) {
      $passed++
    } else {
      $failed++
    }
  }
  [ordered]@{ passed = $passed; failed = $failed } | ConvertTo-Json -Compress
  if ($driverExit -ne 0 -or $expected.Count -gt 0 -or $failed -gt 0) {
    throw "Native stream tests failed (exit $driverExit, missing $($expected.Count), failures $failed). See $logDir\stream-tests.log"
  }
} finally {
  Pop-Location
}
