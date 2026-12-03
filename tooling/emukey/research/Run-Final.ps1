param([Parameter(Mandatory=$true)][string]$Directory)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$target=(Resolve-Path -LiteralPath $Directory).Path
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class FinalCampaignPower { [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags); }'
# Keep the machine awake for this process; no persistent power-plan changes.
[FinalCampaignPower]::SetThreadExecutionState(2147483649) | Out-Null
Push-Location $repo
try {
 foreach($phase in @('e03','e02')) {
  node tooling/emukey/research/final-run.mjs $target $phase
  if($LASTEXITCODE -ne 0){throw "Retained failed $phase attempt; inspect raw/result.json before resume."}
 }
} finally {
 [FinalCampaignPower]::SetThreadExecutionState(2147483648) | Out-Null
 Pop-Location
}
