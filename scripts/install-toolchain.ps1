param([string]$ArchiveDir = '')
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
$project = [IO.Path]::GetFullPath((Split-Path $PSScriptRoot -Parent))
$destination = Join-Path $project 'toolchain'
$work = Join-Path $project 'work'
$downloads = Join-Path $work 'downloads'
$trial = [Guid]::NewGuid().ToString('N')
$stage = Join-Path $work "sdk-$trial"
$lock = Get-Content -LiteralPath "$project\toolchain.lock.json" -Raw | ConvertFrom-Json

if (Test-Path -LiteralPath $destination) {
    throw "Preserving existing path $destination. Set MOON_HOME to a complete SDK, or install in a fresh project copy."
}
if ($ArchiveDir) {
    $ArchiveDir = (Resolve-Path -LiteralPath $ArchiveDir).ProviderPath
}

function Test-MoonProbeArchive([string]$Path, [string]$Digest) {
    (Test-Path -LiteralPath $Path -PathType Leaf) -and
        ((Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -eq $Digest)
}

function Get-MoonProbeArchive($Archive) {
    $name = $Archive.name
    if ($ArchiveDir) {
        $local = Join-Path $ArchiveDir $name
        if (!(Test-Path -LiteralPath $local -PathType Leaf)) { throw "Missing offline archive: $local" }
        if (!(Test-MoonProbeArchive $local $Archive.sha256)) { throw "SHA256 mismatch: $local" }
        return $local
    }

    $cached = Join-Path $downloads $name
    if (Test-MoonProbeArchive $cached $Archive.sha256) { return $cached }
    # A partial file left by the older installer may occupy the normal name.
    # Never overwrite it. Reuse a verified alternate on the next invocation.
    foreach ($alternate in Get-ChildItem -LiteralPath $downloads -Filter "$name.*.ready.zip" -File) {
        if (Test-MoonProbeArchive $alternate.FullName $Archive.sha256) { return $alternate.FullName }
    }
    $part = Join-Path $downloads "$name.$trial.part"
    & curl.exe -q -4 -fL --retry 3 --connect-timeout 15 --max-time 300 $Archive.url -o $part
    if ($LASTEXITCODE -ne 0) { throw "Download failed for $name. Check $part and retry." }
    if (!(Test-MoonProbeArchive $part $Archive.sha256)) {
        throw "SHA256 mismatch: $part. No cache entry was activated."
    }
    if (Test-Path -LiteralPath $cached) { $cached = Join-Path $downloads "$name.$trial.ready.zip" }
    if ([IO.Path]::GetDirectoryName($part) -ne $downloads -or
        [IO.Path]::GetDirectoryName($cached) -ne $downloads) { throw 'Invalid cache path' }
    [IO.File]::Move($part, $cached)
    return $cached
}

# Restore the caller's environment on all failures. The SDK only becomes
# visible to later steps after the entire installation passes verification.
$previous = @{}
foreach ($key in 'TEMP','TMP','TMPDIR','XDG_CACHE_HOME','NODE_COMPILE_CACHE','MOON_HOME','MOON_NO_TELEMETRY','PATH') {
    $previous[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
}
try {
    $env:TEMP = Join-Path $work 'tmp'
    $env:TMP = $env:TEMP
    $env:TMPDIR = $env:TEMP
    $env:XDG_CACHE_HOME = Join-Path $work 'cache'
    $env:NODE_COMPILE_CACHE = Join-Path $work 'node'
    $env:MOON_NO_TELEMETRY = '1'
    foreach ($dir in $env:TEMP, $downloads) {
        [void][IO.Directory]::CreateDirectory($dir)
    }

    $files = @{}
    $names = 'moonbit-windows-x86_64.zip', 'core.zip'
    foreach ($archive in $lock.archives) {
        if ($archive.name -cnotin $names -or $files.ContainsKey($archive.name) -or
            $archive.sha256 -notmatch '^[a-fA-F0-9]{64}$') { throw 'Invalid SDK archive lock' }
        $files[$archive.name] = Get-MoonProbeArchive $archive
    }
    if ($files.Count -ne $names.Count) { throw 'Incomplete SDK archive lock' }

    # Use a unique sibling on the same volume. Existing installations and
    # unsuccessful attempts are never replaced or removed.
    if (Test-Path -LiteralPath $stage) { throw "Staging path already exists: $stage" }
    [IO.Compression.ZipFile]::ExtractToDirectory($files[$names[0]], $stage)
    [IO.Compression.ZipFile]::ExtractToDirectory($files[$names[1]], "$stage\lib")
    $core = Join-Path $stage 'lib\core'
    $manifest = Get-Content -LiteralPath "$core\moon.mod" -Raw
    $ver = [regex]::Escape($lock.core)
    if ($manifest -cnotmatch '(?m)^\s*name\s*=\s*"moonbitlang/core"\s*$' -or
        $manifest -cnotmatch ('(?m)^\s*version\s*=\s*"' + $ver + '"\s*$')) {
        throw "Expected moonbitlang/core $($lock.core) under $core"
    }
    foreach ($tool in 'moon','moonc','moonrun') {
        if (!(Test-Path -LiteralPath "$stage\bin\$tool.exe" -PathType Leaf)) { throw "Missing staged $tool.exe" }
    }
    $env:MOON_HOME = $stage
    $env:PATH = "$stage\bin;$($previous['PATH'])"
    Push-Location -LiteralPath $core
    try {
        $versions = @(& "$stage\bin\moon.exe" version --all)
        if ($LASTEXITCODE -ne 0) { throw 'Staged moon version --all failed' }
        foreach ($tool in 'moon','moonc') {
            $prefix = [regex]::Escape("$tool $($lock.$tool)")
            if (!($versions -cmatch "^$prefix(\s|$)")) { throw "Unexpected staged version of $tool" }
        }
        & "$stage\bin\moon.exe" bundle --target native --warn-list '-a'
        if ($LASTEXITCODE -ne 0) { throw 'Native core bundling failed' }
        foreach ($file in 'builtin.core','builtin.mi') {
            $path = "$core\_build\native\release\bundle\builtin\$file"
            if (!(Test-Path -LiteralPath $path -PathType Leaf) -or (Get-Item -LiteralPath $path).Length -eq 0) {
                throw "Missing native bundle output: $path"
            }
        }
    } finally {
        Pop-Location
    }
    if ((Get-Item -LiteralPath $stage).Parent.FullName -ne $work -or
        [IO.Path]::GetDirectoryName($destination) -ne $project) { throw 'Install path mismatch' }
    # Directory.Move fails if a different installer won the destination.
    [IO.Directory]::Move($stage, $destination)
} catch {
    $hint = if (Test-Path -LiteralPath $stage) { " Staging retained at $stage." } else { '' }
    throw "SDK not activated at $destination.$hint $($_.Exception.Message)"
} finally {
    foreach ($key in $previous.Keys) {
        [Environment]::SetEnvironmentVariable($key, $previous[$key], 'Process')
    }
}
$env:MOON_HOME = $destination
$env:PATH = "$destination\bin;$($previous['PATH'])"
foreach ($line in $versions) { Write-Output $line.Replace($stage, $destination) }
