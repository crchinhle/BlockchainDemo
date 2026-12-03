param([Parameter(Mandatory=$true)][string]$Directory,[Parameter(Mandatory=$true)][int]$SupervisorPid)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$target=(Resolve-Path -LiteralPath $Directory).Path
while(Get-Process -Id $SupervisorPid -ErrorAction SilentlyContinue){Start-Sleep -Seconds 15}
if(Test-Path -LiteralPath (Join-Path $target 'campaign.lock')){throw 'Campaign lock remains; inspect interruption.'}
$results=@(Get-ChildItem -LiteralPath (Join-Path $target 'e02c-valid-old-token/raw') -Recurse -Filter result.json | ForEach-Object {Get-Content -LiteralPath $_.FullName -Raw | ConvertFrom-Json} | Where-Object {$_.validation.valid})
if($results.Count -ne 24){throw 'Formal inventory incomplete; retain evidence and inspect before finalization.'}
Push-Location $repo
try {
 node tooling/emukey/research/review5-export-runs.mjs $target
 if($LASTEXITCODE -ne 0){throw 'Service evidence export failed'}
 python tooling/emukey/research/review5-e02c.py $target (Join-Path $target 'e02c-valid-old-token/analysis')
 if($LASTEXITCODE -ne 0){throw 'E02C analysis failed'}
 python tooling/emukey/research/package-review5.py $target
 if($LASTEXITCODE -ne 0){throw 'Review5 package verification failed'}
 Write-Output 'REVIEW5_PACKAGE_VERIFIED'
} finally {Pop-Location}
