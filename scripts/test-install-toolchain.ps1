# Standalone Windows fixture. Requires PowerShell 7 and MinGW, never accesses the network.
param(
    [Parameter(Mandatory=$true)][string]$OutDir,
    [string]$ArchiveDir = ''
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$root = Split-Path $PSScriptRoot -Parent
$installer = Join-Path $PSScriptRoot 'install-toolchain.ps1'
$lockFile = Join-Path $root 'toolchain.lock.json'
$pin = Get-Content -LiteralPath $lockFile -Raw | ConvertFrom-Json
$compilerName = 'moonbit-windows-x86_64.zip'
$out = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutDir)
if (Test-Path -LiteralPath $out) { throw "Choose a fresh test directory: $out" }
if ($ArchiveDir) { $ArchiveDir = (Resolve-Path -LiteralPath $ArchiveDir).ProviderPath }
$mock = Join-Path $out 'mock'
$fixtures = Join-Path $out 'archives'
$cases = [Collections.Generic.List[string]]::new()
$gcc = if ($env:MOONPROBE_GCC_BIN) { Join-Path $env:MOONPROBE_GCC_BIN 'gcc.exe' } else {
    (Get-Command gcc.exe -CommandType Application -ErrorAction Stop).Source
}

function Assert-MoonProbeInstall([bool]$Condition, [string]$Reason) {
    if (!$Condition) { throw $Reason }
}

function Write-MoonProbeFixture([string]$Path, [string]$Text) {
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($Path))
    [IO.File]::WriteAllText($Path, $Text)
}

function New-MoonProbeInstallCase([string]$Name, [string]$Core = "$fixtures\core.zip") {
    $folder = Join-Path $out $Name
    [void][IO.Directory]::CreateDirectory("$folder\scripts")
    Copy-Item -LiteralPath $installer -Destination "$folder\scripts"
    $mockLock = Get-Content -LiteralPath $lockFile -Raw | ConvertFrom-Json
    foreach ($item in $mockLock.archives) {
        $file = if ($item.name -eq 'core.zip') { $Core } else { "$fixtures\$compilerName" }
        $item.sha256 = (Get-FileHash -LiteralPath $file).Hash
        $item.url = $file
        $item.official_checksum_verified = $false
    }
    Write-MoonProbeFixture "$folder\toolchain.lock.json" ($mockLock | ConvertTo-Json -Depth 5)
    return $folder
}

function Invoke-MoonProbeInstallTrial(
    [string]$Label, [string]$Folder, [string]$Mode, [string]$ExpectedError = '', [string]$Offline = ''
) {
    $env:MOONPROBE_INSTALL_TRIAL = $Mode
    $env:MOONPROBE_INSTALL_LOG = Join-Path $out "$Label.curl"
    $pathBefore = $env:PATH
    $homeBefore = $env:MOON_HOME
    $tmpBefore = $env:TEMP
    $location = (Get-Location).Path
    try {
        $failure = ''
        try {
            & "$Folder\scripts\install-toolchain.ps1" -ArchiveDir $Offline *> "$out\$Label.log"
        } catch {
            $failure = $_.Exception.Message
            Write-MoonProbeFixture "$out\$Label.err" $failure
        }
        Assert-MoonProbeInstall ((Get-Location).Path -eq $location) "$Label changed working directory"
        if ($ExpectedError) {
            Assert-MoonProbeInstall ($failure.Contains($ExpectedError)) "$Label expected $ExpectedError, got $failure"
            Assert-MoonProbeInstall ($env:MOON_HOME -eq $homeBefore -and $env:PATH -eq $pathBefore -and
                $env:TEMP -eq $tmpBefore) "$Label leaked a staging environment"
            if ($ExpectedError -ne 'Preserving existing path') {
                Assert-MoonProbeInstall (!(Test-Path -LiteralPath "$Folder\toolchain")) "$Label activated a partial SDK"
            }
        } else {
            Assert-MoonProbeInstall (!$failure) "$Label failed: $failure"
            Assert-MoonProbeInstall ($env:MOON_HOME -eq "$Folder\toolchain" -and
                (Test-Path -LiteralPath "$Folder\toolchain\lib\core\_build\native\release\bundle\builtin\builtin.mi")) "$Label missing SDK"
        }
        if ($Offline) {
            Assert-MoonProbeInstall (!(Test-Path -LiteralPath $env:MOONPROBE_INSTALL_LOG)) "$Label tried to download"
        }
        $cases.Add($Label)
    } finally {
        $env:PATH = $pathBefore
        $env:MOON_HOME = $homeBefore
        $env:TEMP = $tmpBefore
    }
}

$initial = @{}
foreach ($key in 'TEMP','TMP','TMPDIR','XDG_CACHE_HOME','NODE_COMPILE_CACHE','PATH','MOON_HOME',
    'MOONPROBE_INSTALL_TRIAL','MOONPROBE_INSTALL_LOG','MOON_NO_TELEMETRY') {
    $initial[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
}
try {
    foreach ($dir in $mock, $fixtures, "$out\tmp", "$mock\compiler\bin", "$mock\core\core") {
        [void][IO.Directory]::CreateDirectory($dir)
    }
    $env:TEMP = $env:TMP = $env:TMPDIR = "$out\tmp"
    $env:XDG_CACHE_HOME = "$out\cache"
    $env:NODE_COMPILE_CACHE = "$out\node"
    $env:MOON_NO_TELEMETRY = '1'
    $env:MOON_HOME = "$out\caller"
    # The test double only reads local fixture paths. Its download mode is
    # selected by curl's -q argument. Otherwise it impersonates the SDK.
    $fakeSource = @'
#include <windows.h>
#include <stdio.h>
#include <direct.h>
#include <wchar.h>
#include <stdlib.h>
static int put_file(const wchar_t *path) {
    FILE *f = _wfopen(path,L"wb");
    if (!f) return 91;
    fputs("fixture", f);
    return fclose(f);
}
int wmain(int argc, wchar_t **argv) {
    const wchar_t *mode = _wgetenv(L"MOONPROBE_INSTALL_TRIAL");
    if (!mode || argc < 2) return 93;
    if (!wcscmp(argv[1], L"-q")) {
        if (argc < 5 || wcscmp(argv[argc-2],L"-o")) return 94;
        const wchar_t *src = argv[argc-3], *dst = argv[argc-1];
        int core = wcsstr(src,L"core.zip") != NULL;
        FILE *f = _wfopen(_wgetenv(L"MOONPROBE_INSTALL_LOG"),L"ab");
        if (!f) return 95;
        fputs(core ? "core\n" : "compiler\n",f);
        fclose(f);
        if (core && (!wcscmp(mode,L"drop") || !wcscmp(mode,L"corrupt"))) {
            put_file(dst);
            return !wcscmp(mode,L"drop") ? 18 : 0;
        }
        return CopyFileW(src,dst,TRUE) ? 0 : 96;
    }
    if (!wcscmp(argv[1], L"version")) {
        puts(!wcscmp(mode,L"wrong") ? "moon other" : "moon @MOON@");
        puts("moonc @MOONC@");
        return !wcscmp(mode,L"exit") ? 41 : 0;
    }
    if (wcscmp(argv[1], L"bundle")) return 97;
    if (!wcscmp(mode, L"bundle")) return 42;
    if (!wcscmp(mode, L"empty")) return 0;
    _mkdir("_build");
    _mkdir("_build/native");
    _mkdir("_build/native/release");
    _mkdir("_build/native/release/bundle");
    _mkdir("_build/native/release/bundle/builtin");
    return put_file(L"_build/native/release/bundle/builtin/builtin.mi")
        || put_file(L"_build/native/release/bundle/builtin/builtin.core");
}
'@
    Write-MoonProbeFixture "$mock\fake.c" ($fakeSource.Replace('@MOON@',$pin.moon).Replace('@MOONC@',$pin.moonc))
    & $gcc -municode -Os -s "$mock\fake.c" -o "$mock\curl.exe"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot build local fixture' }
    $env:PATH = "$mock;$($initial['PATH'])"
    Assert-MoonProbeInstall ((Get-Command curl.exe).Source -eq "$mock\curl.exe") 'Local curl fixture unavailable'
    foreach ($tool in 'moon','moonc','moonrun') {
        Copy-Item -LiteralPath "$mock\curl.exe" -Destination "$mock\compiler\bin\$tool.exe"
    }
    $declaration = 'name = "moonbitlang/core"' + [Environment]::NewLine + 'version = "' + $pin.core + '"'
    Write-MoonProbeFixture "$mock\core\core\moon.mod" $declaration
    [IO.Compression.ZipFile]::CreateFromDirectory("$mock\compiler", "$fixtures\$compilerName")
    [IO.Compression.ZipFile]::CreateFromDirectory("$mock\core", "$fixtures\core.zip")
    $before = (Get-FileHash -LiteralPath "$fixtures\core.zip").Hash

    $offline = New-MoonProbeInstallCase 'offline SDK'
    [void][IO.Directory]::CreateDirectory("$mock\missing")
    Copy-Item -LiteralPath "$fixtures\$compilerName" -Destination "$mock\missing"
    Invoke-MoonProbeInstallTrial 'missing' $offline 'ok' 'Missing offline archive' "$mock\missing"
    Write-MoonProbeFixture "$mock\missing\core.zip" 'partial'
    Invoke-MoonProbeInstallTrial 'mismatch' $offline 'ok' 'SHA256 mismatch' "$mock\missing"
    Assert-MoonProbeInstall (!(Get-ChildItem "$offline\work" -Directory -Filter 'sdk-*')) 'Extracted before both archives passed'
    Invoke-MoonProbeInstallTrial 'offline-complete' $offline 'ok' '' $fixtures
    $existing = (Get-FileHash "$offline\toolchain\bin\moon.exe").Hash
    Invoke-MoonProbeInstallTrial 'preserved' $offline 'ok' 'Preserving existing path' $fixtures
    Assert-MoonProbeInstall ($existing -eq (Get-FileHash "$offline\toolchain\bin\moon.exe").Hash) 'Changed installed compiler'

    $online = New-MoonProbeInstallCase 'interruption'
    Invoke-MoonProbeInstallTrial 'drop' $online 'drop' 'Download failed'
    Invoke-MoonProbeInstallTrial 'corrupt' $online 'corrupt' 'SHA256 mismatch'
    Assert-MoonProbeInstall (!(Test-Path -LiteralPath "$online\work\downloads\core.zip")) 'Activated partial archive'
    Assert-MoonProbeInstall (@(Get-ChildItem "$online\work\downloads" -Filter '*.part').Count -eq 2) 'Lost download evidence'
    Invoke-MoonProbeInstallTrial 'retry' $online 'ok'
    Assert-MoonProbeInstall ((Get-Content "$out\retry.curl" -Raw).Trim() -eq 'core') 'Repeated a verified download'

    $legacy = New-MoonProbeInstallCase 'legacy'
    Write-MoonProbeFixture "$legacy\work\downloads\core.zip" 'pre-existing incomplete download'
    Invoke-MoonProbeInstallTrial 'bundle' $legacy 'bundle' 'Native core bundling failed'
    $retained = @(Get-ChildItem "$legacy\work" -Directory -Filter 'sdk-*')
    Assert-MoonProbeInstall ($retained.Count -eq 1) 'Missing failed staging directory'
    Invoke-MoonProbeInstallTrial 'resume' $legacy 'ok'
    Assert-MoonProbeInstall (!(Test-Path "$out\resume.curl")) 'Did not reuse verified alternate'
    Assert-MoonProbeInstall ((Get-Content "$legacy\work\downloads\core.zip" -Raw) -ceq 'pre-existing incomplete download') 'Replaced legacy file'
    Assert-MoonProbeInstall (Test-Path -LiteralPath $retained[0].FullName) 'Removed staging directory'

    $broken = New-MoonProbeInstallCase 'build'
    Invoke-MoonProbeInstallTrial 'version' $broken 'wrong' 'Unexpected staged version' $fixtures
    Invoke-MoonProbeInstallTrial 'version-exit' $broken 'exit' 'version --all failed' $fixtures
    Invoke-MoonProbeInstallTrial 'bundle-empty' $broken 'empty' 'Missing native bundle output' $fixtures
    Invoke-MoonProbeInstallTrial 'build-recovered' $broken 'ok' '' $fixtures
    Write-MoonProbeFixture "$mock\wrong\core\moon.mod" 'name = "other/core"'
    [IO.Compression.ZipFile]::CreateFromDirectory("$mock\wrong", "$mock\wrong.zip")
    $wrong = New-MoonProbeInstallCase 'wrong-core' "$mock\wrong.zip"
    Invoke-MoonProbeInstallTrial 'wrong-core' $wrong 'ok' 'Expected moonbitlang/core'
    Assert-MoonProbeInstall ((Get-FileHash "$fixtures\core.zip").Hash -eq $before) 'Altered archive'

    if ($ArchiveDir) {
        $real = Join-Path $out 'real SDK'
        [void][IO.Directory]::CreateDirectory("$real\scripts")
        Copy-Item -LiteralPath $installer -Destination "$real\scripts"
        Copy-Item -LiteralPath $lockFile -Destination $real
        Invoke-MoonProbeInstallTrial 'real' $real 'ok' '' $ArchiveDir
        $env:MOON_HOME = "$real\toolchain"
        $env:PATH = "$real\toolchain\bin;$($initial['PATH'])"
        Write-MoonProbeFixture "$real\consumer\moon.mod" 'name = "example/sdk_trial"'
        Write-MoonProbeFixture "$real\consumer\moon.pkg" 'pkgtype(kind: "executable")'
        Write-MoonProbeFixture "$real\consumer\main.mbt" 'fn main { println("ready") }'
        Push-Location -LiteralPath "$real\consumer"
        try {
            & "$real\toolchain\bin\moon.exe" check --target native --frozen *> "$out\real-native.log"
            if ($LASTEXITCODE -ne 0) { throw 'Relocated native check failed' }
            foreach ($target in 'js','wasm-gc') {
                $text = & "$real\toolchain\bin\moon.exe" run . --target $target --frozen 2> "$out\real-$target.log"
                if ($LASTEXITCODE -ne 0 -or $text -cne 'ready') { throw "Relocated SDK failed $target" }
            }
        } finally {
            Pop-Location
        }
    }
    $summary = [ordered]@{status='PASS'; passed=$cases.Count; realSDK=[bool]$ArchiveDir; cases=$cases.ToArray()}
    $json = $summary | ConvertTo-Json -Compress
    Write-MoonProbeFixture "$out\summary.json" $json
    Write-Output $json
} finally {
    foreach ($key in $initial.Keys) {
        [Environment]::SetEnvironmentVariable($key, $initial[$key], 'Process')
    }
}
