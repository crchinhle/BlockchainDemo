param([string]$Previous,[string]$Directory)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
Push-Location $repo
try {
 while(Test-Path (Join-Path $Previous 'runner.lock')) { Start-Sleep -Seconds 5 }
 & EmuKey/backend/.research-local/python/Scripts/python.exe tooling/emukey/research/prepare-followup-v2.py $Previous $Directory
 if($LASTEXITCODE -ne 0){throw 'Preparation failed'}
 corepack pnpm --dir EmuKey/backend build
 if($LASTEXITCODE -ne 0){throw 'Build failed'}
 $listeners=Get-NetTCPConnection -LocalPort 3100 -State Listen -ErrorAction SilentlyContinue
 foreach($listener in $listeners){
  $proc=Get-CimInstance Win32_Process -Filter "ProcessId = $($listener.OwningProcess)"
  if($proc.Name -ne 'node.exe' -or $proc.CommandLine -notmatch 'dist[/\\]entrypoints[/\\]research[/\\]main.js'){throw 'Unexpected process on API port; leave it untouched'}
  Stop-Process -Id $proc.ProcessId
 }
 $env:RESEARCH_DECISION_TRACE='1'
 Start-Process -FilePath (Get-Command node).Source -ArgumentList 'dist/entrypoints/research/main.js' -WorkingDirectory (Join-Path $repo 'EmuKey/backend') -WindowStyle Hidden -RedirectStandardOutput (Join-Path $Directory 'api-v2.log') -RedirectStandardError (Join-Path $Directory 'api-v2.err.log')
 for($i=0;$i -lt 100;$i++){if(Get-NetTCPConnection -LocalPort 3100 -State Listen -ErrorAction SilentlyContinue){break};Start-Sleep -Milliseconds 500}
 & tooling/emukey/research/Run-ReviewerFollowup.ps1 -Directory $Directory -Foreground
} finally {Pop-Location}
