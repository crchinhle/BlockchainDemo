param([Parameter(Mandatory=$true)][string]$Directory,[Parameter(Mandatory=$true)][int]$SupervisorPid)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$target=(Resolve-Path -LiteralPath $Directory).Path
# This observer does not alter the frozen experiment schedule or live runtime.
while(Get-Process -Id $SupervisorPid -ErrorAction SilentlyContinue){Start-Sleep -Seconds 15}
if(Test-Path -LiteralPath (Join-Path $target 'campaign.lock')){throw 'Campaign lock remains: inspect interruption before finalization.'}
Push-Location $repo
try {
 $analysis=Join-Path $target 'analysis'
 if(Test-Path -LiteralPath $analysis){throw 'Refusing to replace existing final analysis.'}
 python tooling/emukey/research/analyze-final.py $target $analysis
 if($LASTEXITCODE -ne 0){throw 'Offline analysis failed; raw retained.'}
 Push-Location EmuKey/frontend
 try {node scripts/research-e2e.mjs *> (Join-Path $target 'checks/ui-e2e.log');$uiExit=$LASTEXITCODE} finally {Pop-Location}
 @{exitCode=$uiExit;scope='post-formal UI regression';completedAt=(Get-Date).ToUniversalTime().ToString('o')} | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath (Join-Path $target 'checks/ui-e2e-result.json')
 python tooling/emukey/research/package-final.py $target
 if($LASTEXITCODE -ne 0){throw 'Packaging verification failed; inspect log.'}
 Write-Output 'FINAL_PACKAGE_VERIFIED'
} finally {Pop-Location}
