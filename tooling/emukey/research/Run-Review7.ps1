param(
    [string]$Evidence = (Join-Path (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path 'EmuKey/backend/.research-local/evidence/EmuKey_Review7_20261204'),
    [string]$StateFile = (Join-Path (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path 'REVIEW7_STATE.md'),
    [ValidateSet('e12','e13','e16','e14','e13b')][string[]]$Phases = @('e12','e13','e16','e14','e13b'),
    [switch]$DryRun
)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
Set-Location $repo
$utf8 = New-Object System.Text.UTF8Encoding($false)
$failed = $false
$blocked = $false
$powerActive = $false
$log = Join-Path $Evidence ("run-review7-{0}.log" -f (Get-Date -Format 'yyyyMMdd-HHmmss'))
function Edit-State([scriptblock]$edit) {
    for ($attempt = 1; $attempt -le 5; $attempt++) {
        try {
            $stream = [IO.File]::Open($StateFile, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
            try {
                $reader = New-Object IO.StreamReader($stream, [Text.Encoding]::UTF8, $true, 1024, $true)
                $content = $reader.ReadToEnd()
                $updated = & $edit $content
                $bytes = $utf8.GetBytes($updated)
                $stream.Position = 0; $stream.SetLength(0); $stream.Write($bytes, 0, $bytes.Length); $stream.Flush()
            } finally { $stream.Dispose() }
            return
        } catch [System.IO.IOException] { if ($attempt -eq 5) { throw }; Start-Sleep -Milliseconds 200 }
    }
}
function Set-State([string]$key, [string]$value) {
    Edit-State { param($content)
        $pattern = '(?m)^' + [regex]::Escape($key) + ':[^\r\n]*'
        if ([regex]::IsMatch($content, $pattern)) { return [regex]::Replace($content, $pattern, [Text.RegularExpressions.MatchEvaluator]{ param($m) "${key}: $value" }, 1) }
        return "${key}: $value`r`n$content"
    }
}
function Incident([string]$message) {
    Edit-State { param($content)
        $pattern = '(?m)^## Sự cố[^\S\r\n]*(?:\r?\n|$)'
        $match = [regex]::Match($content, $pattern)
        if (!$match.Success) { throw 'Missing ## Sự cố in STATE' }
        $newline = if ($content.Contains("`r`n")) { "`r`n" } else { "`n" }
        $insert = "- $((Get-Date).ToString('o')): $message$newline"
        if (!$match.Value.EndsWith("`n")) { $insert = $newline + $insert }
        return $content.Insert($match.Index + $match.Length, $insert)
    }
}
function Update-Time { Set-State 'UPDATED' ((Get-Date).ToString('o')) }
function Log([string]$message) { $line = "$((Get-Date).ToString('o')) $message"; Write-Host $line; [IO.File]::AppendAllText($log, $line + [Environment]::NewLine, $utf8) }
function Check-Environment {
    if ($DryRun) { return 'OK' }
    try {
        if ((Invoke-WebRequest 'http://127.0.0.1:3100/api/research/docs' -UseBasicParsing -TimeoutSec 10).StatusCode -ne 200) { return 'UNAVAILABLE' }
        function Rpc([string]$method) { Invoke-RestMethod 'http://127.0.0.1:58545' -Method Post -TimeoutSec 10 -ContentType 'application/json' -Body (@{jsonrpc='2.0';id=1;method=$method;params=@()} | ConvertTo-Json -Compress) }
        $chain = Rpc 'eth_chainId'; $metadata = Rpc 'hardhat_metadata'
        if ($chain.result -ne '0x7a69' -or !$metadata.result.instanceId) { return 'UNAVAILABLE' }
        $content = [IO.File]::ReadAllText($StateFile, [Text.Encoding]::UTF8)
        $match = [regex]::Match($content, '(?m)^INSTANCE:\s*([^\r\n]+)')
        if (!$match.Success -or !$match.Groups[1].Value.Trim()) { return 'UNAVAILABLE' }
        if ($metadata.result.instanceId -ne $match.Groups[1].Value.Trim().Trim('`')) { return 'INSTANCE_CHANGED' }
        return 'OK'
    } catch { return 'UNAVAILABLE' }
}
function Require-Environment {
    for ($check = 1; $check -le 10; $check++) {
        $result = Check-Environment
        if ($result -eq 'OK') { return }
        if ($result -eq 'INSTANCE_CHANGED') {
            $script:blocked = $true; Set-State 'PHASE' 'R7_BLOCKED_CHAIN_INSTANCE_CHANGED'; Incident 'CHAIN_INSTANCE_CHANGED'; Update-Time
            throw 'BLOCKED_CHAIN_INSTANCE_CHANGED'
        }
        if ($check -lt 10) { Log "Environment unavailable ($check/10); waiting 60 seconds"; Start-Sleep -Seconds 60 }
    }
    $script:blocked = $true; Set-State 'PHASE' 'R7_BLOCKED_ENVIRONMENT'; Incident 'ENVIRONMENT_UNAVAILABLE after 10 checks'; Update-Time
    throw 'BLOCKED_ENVIRONMENT'
}
function Invoke-Native([string]$exe, [string[]]$arguments, [string]$phase = '') {
    Log "COMMAND $exe $($arguments -join ' ')"
    if ($DryRun) { return 0 }
    $previous = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try {
        & $exe @arguments 2>&1 | ForEach-Object {
            $line = $_.ToString()
            [IO.File]::AppendAllText($log, $line + [Environment]::NewLine, $utf8)
            if ($phase -and $line -match '^EXTERNAL_LOAD\s+(\S+)\s+(\S+)\s*$') { Incident "EXTERNAL_LOAD $phase $($Matches[1]) $($Matches[2])" }
        }
        return $LASTEXITCODE
    } catch { Log "Native command error: $($_.Exception.Message)"; return 1 } finally { $ErrorActionPreference = $previous }
}
function Record-E14Processes {
    if ($DryRun) { Incident 'E14_PRE_PROCESSES DRYRUN'; return }
    $cores = [Environment]::ProcessorCount
    $top = @((Get-Counter '\Process(*)\% Processor Time' -ErrorAction SilentlyContinue).CounterSamples | Where-Object { $_.Status -eq 0 -and $_.InstanceName -notin @('_total','idle') } | Sort-Object CookedValue -Descending | Select-Object -First 15 | ForEach-Object { '{0}={1:N2}%' -f $_.InstanceName, ($_.CookedValue / $cores) })
    $other = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -match '^(node|python|docker)(\.exe)?$' -and $_.CommandLine -notlike '*emukey-research-lab*' } | ForEach-Object { $cmd = [string]$_.CommandLine; if ($cmd.Length -gt 100) { $cmd = $cmd.Substring(0,100) }; '{0} PID={1} {2}' -f $_.Name,$_.ProcessId,($cmd -replace '[\r\n]+',' ') })
    Incident ('E14_PRE_PROCESSES top15: ' + ($top -join '; ') + ' | other: ' + ($other -join '; '))
}
$campaigns = @{ e12='e12-central-2x3'; e13='e13-token-lifetime'; e13b='e13-token-lifetime'; e14='e14-concurrency'; e16='e16-license-count' }
try {
    New-Item -ItemType Directory -Path $Evidence -Force | Out-Null
    Set-State 'FORMAL_PID' "$PID"; Set-State 'PHASE' 'R7_FORMAL_RUNNING'; Update-Time
    if (!$DryRun) {
        Add-Type -TypeDefinition 'using System.Runtime.InteropServices; public static class Review7Power { [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags); }'
        if ([Review7Power]::SetThreadExecutionState([uint32]2147483713) -eq 0) { throw 'Failed to inhibit sleep' }
        $powerActive = $true
    }
    for ($i = 0; $i -lt $Phases.Count; $i++) {
        $phase = $Phases[$i]
        if ($phase -eq 'e14') { Record-E14Processes; Update-Time }
        Set-State 'FORMAL_PROGRESS' "$phase running ($($i+1)/$($Phases.Count)) since $((Get-Date).ToString('o'))"; Update-Time
        $ok = $false
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            Require-Environment
            Log "STEP $phase attempt $attempt"
            $code = Invoke-Native 'node' @('tooling/emukey/research/review7-run.mjs',$Evidence,$phase) $phase
            Update-Time
            if ($code -eq 0) { $ok = $true; break }
            Log "FAILED $phase exit $code"
        }
        if (!$ok) { Incident "FAILED $phase after 3 attempts"; $failed = $true }
        $campaign = Join-Path $Evidence $campaigns[$phase]
        if ($DryRun -or (Test-Path -LiteralPath $campaign -PathType Container)) {
            $analysisCode = Invoke-Native 'python' @('tooling/emukey/research/analyze-review7.py',$phase,$campaign)
            if ($analysisCode -ne 0) { Incident "FAILED analyze $phase exit $analysisCode" }
            Update-Time
        }
        $status = if ($ok) { 'ok' } else { 'failed' }
        Set-State 'FORMAL_PROGRESS' "$phase done $status"; Update-Time
    }
    $packageCode = Invoke-Native 'python' @('tooling/emukey/research/package-review7.py','--evidence',$Evidence)
    if ($packageCode -eq 0) { if ($failed) { Set-State 'PHASE' 'R7_PACKAGED_WITH_FAILURES' } else { Set-State 'PHASE' 'R7_PACKAGED' } }
    else { Incident "FAILED package exit $packageCode"; Set-State 'PHASE' 'R7_PACKAGE_FAILED' }
    Update-Time
} catch {
    if (!$blocked) { try { Incident "ABORTED $($_.Exception.Message)"; Set-State 'PHASE' 'R7_FORMAL_ABORTED'; Update-Time } catch { Write-Error $_ } }
    Write-Host "Stopped: $($_.Exception.Message)"
    exit 1
} finally {
    try { Set-State 'FORMAL_PID' 'none'; Update-Time } finally { if ($powerActive) { [void][Review7Power]::SetThreadExecutionState([uint32]2147483648) } }
}
