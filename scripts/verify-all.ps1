param([switch]$Offline,[string]$Python=$env:MOONPROBE_PYTHON,[string]$OutDir='',[ValidateRange(1,4)][int]$MutationJobs=1)
. "$PSScriptRoot\env.ps1"
if(!$Python){$Python=(Get-Command python.exe -ErrorAction Stop).Source}
$env:PYTHONDONTWRITEBYTECODE='1';$env:PYTHONNOUSERSITE='1'
if(!$OutDir){$OutDir="$ProjectRoot\work\verification-$([DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfff'))"}
& $Python -B "$PSScriptRoot/test-source-identity.py"
if($LASTEXITCODE){throw 'Git checkout or source snapshot checks failed'}
& "$PSScriptRoot\harness.ps1" -Python $Python -OutDir "$OutDir\harness"
& $Python "$PSScriptRoot\verify-process.py" --out "$OutDir\process-case"
if($LASTEXITCODE){throw 'Real tool and process transport verification failed'}
& "$PSScriptRoot\build-native.ps1" -Oracle
& $Python "$PSScriptRoot\verify-depth.py" "$OutDir\independent"
if($LASTEXITCODE){throw 'Independent verification failed'}
& $Python "$PSScriptRoot\verify-mutations.py" "$OutDir\mutations" --jobs $MutationJobs
if($LASTEXITCODE){throw 'Mutation verification failed'}
& $Python -B "$PSScriptRoot\test-mutation-driver.py" "$OutDir\mutations"
if($LASTEXITCODE){throw 'Mutation driver self-check failed'}
& "$PSScriptRoot\benchmark.ps1" -Python $Python -OutDir "$OutDir\benchmark"
$streamArgs = @("$PSScriptRoot/stream-lab.py",'--out',"$OutDir/stream")
if($Offline){$streamArgs+='--offline'}
& $Python -B @streamArgs
if($LASTEXITCODE){throw 'Stream verification failed'}
& "$PSScriptRoot/verify-package.ps1" -OutDir "$OutDir/package"
Write-Output "FULL VERIFICATION PASSED: $OutDir"
