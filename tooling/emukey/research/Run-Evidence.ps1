param([string]$ResumeDirectory)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
Push-Location $repo
try {
  function Test-LabPort([int]$Port) {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.Connect('127.0.0.1', $Port); return $true } catch { return $false } finally { $client.Dispose() }
  }
  if (-not (Test-LabPort 3100)) {
    if ((Test-LabPort 58545) -or (Test-LabPort 5174)) { throw 'Partial local services detected. Restore the existing API; do not start a second chain.' }
    corepack pnpm --dir EmuKey/backend/contracts build
    if ($LASTEXITCODE -ne 0) { throw 'Contract build failed.' }
    corepack pnpm --dir EmuKey/backend build
    if ($LASTEXITCODE -ne 0) { throw 'Backend build failed.' }
    $local = Join-Path $repo 'EmuKey/backend/.research-local'
    New-Item -ItemType Directory -Force -Path $local | Out-Null
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    Start-Process -FilePath (Get-Command node).Source -ArgumentList 'EmuKey/scripts/research-local.mjs' -WorkingDirectory $repo -WindowStyle Hidden -RedirectStandardOutput (Join-Path $local "supervisor-$stamp.log") -RedirectStandardError (Join-Path $local "supervisor-$stamp.err.log")
    for ($i=0; $i -lt 200 -and -not (Test-LabPort 3100); $i++) { Start-Sleep -Milliseconds 300 }
    if (-not (Test-LabPort 3100)) { throw 'Local startup failed; inspect .research-local supervisor log.' }
  }
  if ($ResumeDirectory) { node tooling/emukey/research/run-campaign.mjs $ResumeDirectory }
  else { node tooling/emukey/research/run-campaign.mjs }
  if ($LASTEXITCODE -ne 0) { throw 'Measurement stopped; retain partial evidence.' }
  $evidence = if ($ResumeDirectory) { $ResumeDirectory } else { (Get-ChildItem EmuKey/backend/.research-local/evidence -Directory -Filter 'BlockchainDemo_Evidence_*' | Sort-Object LastWriteTime -Descending | Select-Object -First 1).FullName }
  node tooling/emukey/research/repair-http-campaign.mjs $evidence
  if ($LASTEXITCODE -ne 0) { throw 'Retry stage failed; original raw files preserved.' }
  & EmuKey/backend/.research-local/python/Scripts/python.exe tooling/emukey/research/analyze-campaign.py $evidence
  if ($LASTEXITCODE -notin 0,2) { throw 'Analysis could not read raw evidence.' }
  & EmuKey/backend/.research-local/python/Scripts/python.exe tooling/emukey/research/package-campaign.py $evidence
  if ($LASTEXITCODE -ne 0) { throw 'Package verification failed.' }
} finally { Pop-Location }
