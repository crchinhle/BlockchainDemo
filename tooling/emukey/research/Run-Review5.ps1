param([Parameter(Mandatory=$true)][string]$Directory)
$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../../..')).Path
$target=(Resolve-Path -LiteralPath $Directory).Path
Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class Review5Power { [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags); }'
[Review5Power]::SetThreadExecutionState(2147483649) | Out-Null
Push-Location $repo
try {
 node tooling/emukey/research/final-run.mjs $target e02c
 if($LASTEXITCODE -ne 0){throw 'Retained failed E02C attempt; inspect before resume.'}
} finally {
 [Review5Power]::SetThreadExecutionState(2147483648) | Out-Null
 Pop-Location
}
