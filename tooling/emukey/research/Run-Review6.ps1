param([Parameter(Mandatory=$true)][ValidateSet('P1','P2P3')][string]$Part)
$ErrorActionPreference='Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
Set-Location $repo
$R = Join-Path $repo 'EmuKey/backend/.research-local/evidence/EmuKey_Review6_20261203'
$state = Join-Path $repo 'REVIEW6_STATE.md'
$log = Join-Path $R ("run-review6-{0}-{1}.log" -f $Part,(Get-Date -Format 'yyyyMMdd-HHmmss'))
$failed = $false
function Set-State([string]$key,[string]$value) {
    $text = [IO.File]::ReadAllText($state,[Text.Encoding]::UTF8)
    $text = [regex]::Replace($text,"(?m)^$([regex]::Escape($key))\s*:.*$",{ param($m) "${key}: $value" })
    [IO.File]::WriteAllText($state,$text,(New-Object Text.UTF8Encoding($false)))
}
function Log([string]$message) { $line="$(Get-Date -Format o) $message"; Write-Host $line; Add-Content -LiteralPath $log -Value $line -Encoding UTF8 }
function Incident([string]$message) {
    $text=[IO.File]::ReadAllText($state,[Text.Encoding]::UTF8)
    $text=[regex]::Replace($text,'(?m)^(## Sự cố\s*)$',{param($m) $m.Value+"`r`n- $(Get-Date -Format o): $message`r`n"},1)
    [IO.File]::WriteAllText($state,$text,(New-Object Text.UTF8Encoding($false)))
}
function Check-Environment {
    try {
        if ((Invoke-WebRequest 'http://127.0.0.1:3100/api/research/docs' -UseBasicParsing -TimeoutSec 10).StatusCode -ne 200) { return 'API' }
        function Rpc([string]$method) { (Invoke-RestMethod 'http://127.0.0.1:58545' -Method Post -ContentType 'application/json' -Body (@{jsonrpc='2.0';id=1;method=$method;params=@()} | ConvertTo-Json -Compress)).result }
        if ((Rpc 'eth_chainId') -ne '0x7a69') { return 'CHAIN_ID' }
        $provenance=Join-Path $R 'e04-central-2x2/source-provenance.json'
        if (Test-Path $provenance) { $expected=(Get-Content $provenance -Raw -Encoding UTF8 | ConvertFrom-Json).hardhat.instanceId }
        else { $text=[IO.File]::ReadAllText($state,[Text.Encoding]::UTF8); $match=[regex]::Match($text,'instanceId\s+`?(0x[0-9a-fA-F]+)'); if (!$match.Success) { return 'INSTANCE_UNKNOWN' }; $expected=$match.Groups[1].Value }
        if ((Rpc 'hardhat_metadata').instanceId -ne $expected) { return 'CHAIN_INSTANCE_CHANGED' }
        return $null
    } catch { return 'ENVIRONMENT_UNAVAILABLE' }
}
function Run-Step([string]$name,[string]$exe,[string[]]$arguments,[bool]$retry=$true,[bool]$recordFailure=$true) {
    $reason=Check-Environment
    if ($reason) { Set-State 'PHASE' "BLOCKED_$reason"; Log "BLOCKED_$reason before $name"; throw "BLOCKED_$reason" }
    $attempts=if($retry){3}else{1}
    for($n=1;$n -le $attempts;$n++) {
        Log "STEP $name attempt $n : $exe $($arguments -join ' ')"
        # PS 5.1 wraps native stderr lines as ErrorRecords; with 'Stop' that would abort a healthy run.
        $previousPreference=$ErrorActionPreference; $ErrorActionPreference='Continue'
        try { & $exe @arguments 2>&1 | ForEach-Object { $_.ToString() | Add-Content -LiteralPath $log -Encoding UTF8 }; $code=$LASTEXITCODE } catch { Log $_.Exception.Message; $code=1 } finally { $ErrorActionPreference=$previousPreference }
        if($code -eq 0) { return $true }
        Log "FAILED $name exit $code"
    }
    if($recordFailure) { Incident "FAILED $name after $attempts attempts"; $script:failed=$true }; return $false
}
function Run-Standalone([string]$name,[string]$script) {
    $dir=Join-Path $R $name; $result=Join-Path $dir 'result.json'
    if ((Test-Path $result) -and ((Get-Content $result -Raw -Encoding UTF8 | ConvertFrom-Json).state -eq 'COMPLETED')) { Log "SKIP $name COMPLETED"; return }
    if(Test-Path $dir) { foreach($candidate in (Get-ChildItem -LiteralPath $dir -Directory -Filter 'attempt*')) { $candidateResult=Join-Path $candidate.FullName 'result.json'; if((Test-Path $candidateResult) -and ((Get-Content $candidateResult -Raw -Encoding UTF8 | ConvertFrom-Json).state -eq 'COMPLETED')) { Log "SKIP $name COMPLETED $($candidate.Name)"; return } } }
    $target=$dir
    if(Test-Path $dir) { $i=1; do { $target=Join-Path $dir "attempt$i"; $i++ } while(Test-Path $target) }
    for($i=1;$i -le 3;$i++) {
        if(Run-Step $name 'node' @($script,$target) $false $false) { return }
        $target=Join-Path $dir "attempt$i"; while(Test-Path $target) { $i++; $target=Join-Path $dir "attempt$i" }
    }
    Incident "FAILED $name after 3 attempts"; $script:failed=$true
}
Set-State 'FORMAL_PID' "$PID"
Set-State 'PHASE' "${Part}_FORMAL_RUNNING"
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class Review6Power { [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags); }'
[void][Review6Power]::SetThreadExecutionState([uint32]2147483713)
try {
 if($Part -eq 'P1') {
    [void](Run-Step 'e04' 'node' @('tooling/emukey/research/review6-run.mjs',$R,'e04'))
    Run-Standalone 'e04b-write-cost' 'tooling/emukey/research/e04b-write-cost.mjs'
    Run-Standalone 'e05-contention' 'tests/emukey/research/e05-contention.mjs'
    [void](Run-Step 'e06' 'node' @('tooling/emukey/research/review6-run.mjs',$R,'e06'))
    foreach($pair in @(@('e04','e04-central-2x2'),@('e06','e06-rpc-delay'))) { [void](Run-Step "analyze-$($pair[0])" 'python' @('tooling/emukey/research/analyze-review6.py',$pair[0],(Join-Path $R $pair[1]))) }
 } else {
    # P2/P3 phases live in review6-run-p2.mjs so P1's frozen runner/generator provenance is untouched.
    foreach($phase in @('e08','e07','e09')) { [void](Run-Step $phase 'node' @('tooling/emukey/research/review6-run-p2.mjs',$R,$phase)) }
    $e11=Join-Path $R 'e11-slither'; $e11Result=Join-Path $e11 'result.json'
    if((Test-Path $e11Result) -and ((Get-Content $e11Result -Raw -Encoding UTF8 | ConvertFrom-Json).state -eq 'COMPLETED')) { Log 'SKIP e11 COMPLETED' }
    else { [void](Run-Step 'e11' 'powershell' @('-NoProfile','-ExecutionPolicy','Bypass','-File','tooling/emukey/research/e11-slither.ps1','-OutDir',$e11)) }
    foreach($pair in @(@('e08','e08-revocation-probe'),@('e07','e07-block-interval'))) { if(Test-Path (Join-Path $R $pair[1])) { [void](Run-Step "analyze-$($pair[0])" 'python' @('tooling/emukey/research/analyze-review6-p2.py',$pair[0],(Join-Path $R $pair[1]))) } }
    if(Test-Path (Join-Path $R 'e09-workload')) { [void](Run-Step 'analyze-e09' 'python' @('tooling/emukey/research/analyze-review6.py','e09',(Join-Path $R 'e09-workload'))) }
 }
 $packaged=Run-Step 'package' 'python' @('tooling/emukey/research/package-review6.py',$Part)
 if($packaged) { $suffix=if($failed){'_PACKAGED_WITH_FAILURES'}else{'_PACKAGED'}; Set-State 'PHASE' "$Part$suffix" }
 else { Set-State 'PHASE' "${Part}_PACKAGE_FAILED" }
} catch { Log $_.Exception.Message } finally {
 Set-State 'FORMAL_PID' 'none'; Set-State 'UPDATED' (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
 [void][Review6Power]::SetThreadExecutionState([uint32]2147483648)
 if($packaged) { Start-Process powershell -WindowStyle Hidden -ArgumentList @('-NoProfile','-File',(Join-Path $PSScriptRoot 'Resume-Review6.ps1')) }
}
