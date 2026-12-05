[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$OutDir
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

function Write-Utf8File {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Content
    )
    $parent = Split-Path -Parent $Path
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
    [System.IO.File]::WriteAllText($Path, $Content, $Utf8NoBom)
}

function Write-JsonFile {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)]$Data,
        [int]$Depth = 8
    )
    $json = ($Data | ConvertTo-Json -Depth $Depth) + "`n"
    Write-Utf8File -Path $Path -Content $json
}

function Get-FileSha256 {
    param([Parameter(Mandatory = $true)][string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Invoke-NativeCommand {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $false)][string[]]$Arguments = @(),
        [Parameter(Mandatory = $false)][string]$WorkingDirectory = ''
    )
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $pushed = $false
    try {
        if ($WorkingDirectory) {
            Push-Location -LiteralPath $WorkingDirectory
            $pushed = $true
        }
        $global:LASTEXITCODE = 0
        $rawOutput = & $FilePath @Arguments 2>&1
        $exitCode = $LASTEXITCODE
        $lines = New-Object System.Collections.Generic.List[string]
        foreach ($item in $rawOutput) {
            if ($null -ne $item) {
                $lines.Add($item.ToString())
            }
        }
        return [PSCustomObject]@{
            ExitCode = $exitCode
            Output   = ($lines -join "`n")
        }
    } finally {
        if ($pushed) {
            Pop-Location
        }
        $ErrorActionPreference = $prevEap
    }
}

function Test-SlitherJsonResult {
    param(
        [Parameter(Mandatory = $true)][string]$JsonPath
    )
    if (-not (Test-Path -LiteralPath $JsonPath)) {
        return [PSCustomObject]@{
            Valid         = $false
            FindingsCount = $null
            ErrorMessage  = "Slither JSON output missing: $JsonPath"
        }
    }
    try {
        $raw = [System.IO.File]::ReadAllText($JsonPath, $Utf8NoBom)
        $parsed = $raw | ConvertFrom-Json
        $hasSuccess = $null -ne $parsed -and $null -ne $parsed.PSObject.Properties['success']
        if (-not $hasSuccess -or $parsed.success -ne $true) {
            $errVal = if ($null -ne $parsed -and $null -ne $parsed.PSObject.Properties['error']) { $parsed.error } else { $null }
            $errText = if ($errVal) { [string]$errVal } else { 'slither reported success=false' }
            return [PSCustomObject]@{
                Valid         = $false
                FindingsCount = $null
                ErrorMessage  = $errText
            }
        }
        $detectors = @()
        if ($null -ne $parsed.PSObject.Properties['results'] -and $null -ne $parsed.results -and $null -ne $parsed.results.PSObject.Properties['detectors'] -and $null -ne $parsed.results.detectors) {
            $detectors = @($parsed.results.detectors)
        }
        return [PSCustomObject]@{
            Valid         = $true
            FindingsCount = $detectors.Count
            ErrorMessage  = $null
        }
    } catch {
        return [PSCustomObject]@{
            Valid         = $false
            FindingsCount = $null
            ErrorMessage  = "Failed to parse Slither JSON ($JsonPath): $($_.Exception.Message)"
        }
    }
}

$StartedAt = (Get-Date).ToUniversalTime().ToString('o')
$Errors = New-Object System.Collections.Generic.List[string]

$RepoRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..\..')).Path
$OutDirFull = if ([System.IO.Path]::IsPathRooted($OutDir)) {
    [System.IO.Path]::GetFullPath($OutDir)
} else {
    [System.IO.Path]::GetFullPath((Join-Path (Get-Location).Path $OutDir))
}

$RawDir = Join-Path $OutDirFull 'raw'
$AnalysisDir = Join-Path $OutDirFull 'analysis'
New-Item -ItemType Directory -Path $OutDirFull -Force | Out-Null
New-Item -ItemType Directory -Path $RawDir -Force | Out-Null
New-Item -ItemType Directory -Path $AnalysisDir -Force | Out-Null

$PrimaryRel = 'EmuKey/backend/contracts/solidity/ResearchLicenseRegistryV2.sol'
$PrimaryPath = Join-Path $RepoRoot 'EmuKey\backend\contracts\solidity\ResearchLicenseRegistryV2.sol'
$MutantRel = 'tests/emukey/research/fixtures/MutantRegistryNoCap.sol'
$MutantPath = Join-Path $RepoRoot 'tests\emukey\research\fixtures\MutantRegistryNoCap.sol'
$HardhatConfigPath = Join-Path $RepoRoot 'EmuKey\backend\contracts\hardhat.config.ts'
$ContractsPkgPath = Join-Path $RepoRoot 'EmuKey\backend\contracts\package.json'
$ReportScriptPath = Join-Path $RepoRoot 'tooling\emukey\research\e11-report.py'

$ContractSha256 = $null
$MutantSha256 = $null
if (Test-Path -LiteralPath $PrimaryPath) {
    $ContractSha256 = Get-FileSha256 -Path $PrimaryPath
} else {
    $Errors.Add("Primary contract not found: $PrimaryPath")
}
if (Test-Path -LiteralPath $MutantPath) {
    $MutantSha256 = Get-FileSha256 -Path $MutantPath
} else {
    $Errors.Add("Mutant reference contract not found: $MutantPath")
}

# Step 1: Isolated venv under .research-local/review6-slither-venv
$VenvDir = Join-Path $RepoRoot '.research-local\review6-slither-venv'
$VenvScripts = Join-Path $VenvDir 'Scripts'
$VenvPython = Join-Path $VenvScripts 'python.exe'
$VenvSlither = Join-Path $VenvScripts 'slither.exe'
$VenvSolcSelect = Join-Path $VenvScripts 'solc-select.exe'
$VenvSolc = Join-Path $VenvScripts 'solc.exe'

$VenvCreated = $false
$PipInstallRan = $false
$PipInstallOutput = ''
$SlitherVersion = $null
$SolcSelectVersion = $null
$VenvPythonVersion = $null
$InstalledPackages = [ordered]@{}

try {
    if (-not (Test-Path -LiteralPath $VenvPython)) {
        $venvParent = Split-Path -Parent $VenvDir
        if (-not (Test-Path -LiteralPath $venvParent)) {
            New-Item -ItemType Directory -Path $venvParent -Force | Out-Null
        }
        $mkVenv = Invoke-NativeCommand -FilePath 'python' -Arguments @('-m', 'venv', $VenvDir) -WorkingDirectory $RepoRoot
        if ($mkVenv.ExitCode -ne 0 -or -not (Test-Path -LiteralPath $VenvPython)) {
            $Errors.Add("Failed to create venv at $VenvDir (exit=$($mkVenv.ExitCode)): $($mkVenv.Output)")
        } else {
            $VenvCreated = $true
        }
    }

    if (Test-Path -LiteralPath $VenvPython) {
        $env:VIRTUAL_ENV = $VenvDir
        $env:PATH = "$VenvScripts;$env:PATH"

        if (-not (Test-Path -LiteralPath $VenvSlither) -or -not (Test-Path -LiteralPath $VenvSolcSelect)) {
            $PipInstallRan = $true
            $pipRes = Invoke-NativeCommand -FilePath $VenvPython -Arguments @('-m', 'pip', 'install', '--disable-pip-version-check', 'slither-analyzer', 'solc-select') -WorkingDirectory $RepoRoot
            $PipInstallOutput = $pipRes.Output
            if ($pipRes.ExitCode -ne 0) {
                $Errors.Add("pip install slither-analyzer solc-select failed (exit=$($pipRes.ExitCode)): $($pipRes.Output)")
            }
        }

        $pyVerRes = Invoke-NativeCommand -FilePath $VenvPython -Arguments @('--version')
        if ($pyVerRes.ExitCode -eq 0) {
            $VenvPythonVersion = $pyVerRes.Output.Trim()
        }

        if (Test-Path -LiteralPath $VenvSlither) {
            $slVerRes = Invoke-NativeCommand -FilePath $VenvSlither -Arguments @('--version')
            if ($slVerRes.ExitCode -eq 0) {
                $SlitherVersion = $slVerRes.Output.Trim()
            }
        }

        foreach ($pkg in @('slither-analyzer', 'solc-select', 'crytic-compile')) {
            $showRes = Invoke-NativeCommand -FilePath $VenvPython -Arguments @('-m', 'pip', 'show', $pkg)
            if ($showRes.ExitCode -eq 0) {
                $m = [regex]::Match($showRes.Output, '(?m)^Version:\s*(.+)$')
                if ($m.Success) {
                    $InstalledPackages[$pkg] = $m.Groups[1].Value.Trim()
                }
            }
        }
        if ($InstalledPackages.Contains('solc-select')) {
            $SolcSelectVersion = $InstalledPackages['solc-select']
        }
        if (-not $SlitherVersion -and $InstalledPackages.Contains('slither-analyzer')) {
            $SlitherVersion = $InstalledPackages['slither-analyzer']
        }
    }
} catch {
    $Errors.Add("Venv setup exception: $($_.Exception.Message)")
}

# Step 2: Detect solc version and compiler settings from EmuKey/backend/contracts
$TargetSolcVersion = '0.8.34'
$OptimizerEnabled = $true
$OptimizerRuns = 200
$ViaIR = $true
$EvmVersion = ''
$HardhatVersion = $null

try {
    if (Test-Path -LiteralPath $ContractsPkgPath) {
        $pkgJson = [System.IO.File]::ReadAllText($ContractsPkgPath, $Utf8NoBom) | ConvertFrom-Json
        if ($null -ne $pkgJson.PSObject.Properties['devDependencies'] -and $null -ne $pkgJson.devDependencies -and $null -ne $pkgJson.devDependencies.PSObject.Properties['hardhat'] -and $null -ne $pkgJson.devDependencies.hardhat) {
            $HardhatVersion = [string]$pkgJson.devDependencies.hardhat
        }
    }
    if (Test-Path -LiteralPath $HardhatConfigPath) {
        $hhText = [System.IO.File]::ReadAllText($HardhatConfigPath, $Utf8NoBom)
        $mVer = [regex]::Match($hhText, "version\s*:\s*['""]([0-9]+\.[0-9]+\.[0-9]+)['""]")
        if ($mVer.Success) {
            $TargetSolcVersion = $mVer.Groups[1].Value
        }
        $mOptEn = [regex]::Match($hhText, "optimizer\s*:\s*\{[^}]*enabled\s*:\s*(true|false)")
        if ($mOptEn.Success) {
            $OptimizerEnabled = ($mOptEn.Groups[1].Value -eq 'true')
        }
        $mOptRuns = [regex]::Match($hhText, "optimizer\s*:\s*\{[^}]*runs\s*:\s*(\d+)")
        if ($mOptRuns.Success) {
            $OptimizerRuns = [int]$mOptRuns.Groups[1].Value
        }
        $mViaIr = [regex]::Match($hhText, "viaIR\s*:\s*(true|false)")
        if ($mViaIr.Success) {
            $ViaIR = ($mViaIr.Groups[1].Value -eq 'true')
        }
        $mEvm = [regex]::Match($hhText, "evmVersion\s*:\s*['""]([a-zA-Z0-9_]+)['""]")
        if ($mEvm.Success) {
            $EvmVersion = $mEvm.Groups[1].Value
        }
    }
} catch {
    $Errors.Add("Failed to inspect contracts config: $($_.Exception.Message)")
}

$SolcMethod = 'unavailable'
$SolcExecutable = $null
$ResolvedSolcVersion = $null
$SolcFallbackNotes = New-Object System.Collections.Generic.List[string]

$env:SOLC_VERSION = $TargetSolcVersion

if (Test-Path -LiteralPath $VenvSolcSelect) {
    $instRes = Invoke-NativeCommand -FilePath $VenvSolcSelect -Arguments @('install', $TargetSolcVersion) -WorkingDirectory $RepoRoot
    $useRes = Invoke-NativeCommand -FilePath $VenvSolcSelect -Arguments @('use', $TargetSolcVersion) -WorkingDirectory $RepoRoot
    $verRes = $null
    if (Test-Path -LiteralPath $VenvSolc) {
        $verRes = Invoke-NativeCommand -FilePath $VenvSolc -Arguments @('--version') -WorkingDirectory $RepoRoot
    }
    if ($null -ne $verRes -and $verRes.ExitCode -eq 0 -and $verRes.Output -match [regex]::Escape($TargetSolcVersion)) {
        $SolcMethod = 'solc-select'
        $SolcExecutable = $VenvSolc
        $mSolcVer = [regex]::Match($verRes.Output, '(?m)^Version:\s*(.+)$')
        if ($mSolcVer.Success) {
            $ResolvedSolcVersion = $mSolcVer.Groups[1].Value.Trim()
        } else {
            $ResolvedSolcVersion = $TargetSolcVersion
        }
    } else {
        $detail = "solc-select could not provide solc $TargetSolcVersion (installExit=$($instRes.ExitCode), useExit=$($useRes.ExitCode))"
        Write-Warning $detail
        $SolcFallbackNotes.Add($detail)

        $solcjsCandidates = @(
            (Join-Path $RepoRoot 'EmuKey\backend\contracts\node_modules\.bin\solcjs.cmd'),
            (Join-Path $RepoRoot 'EmuKey\backend\node_modules\.bin\solcjs.cmd'),
            (Join-Path $RepoRoot 'node_modules\.bin\solcjs.cmd')
        )
        foreach ($cand in $solcjsCandidates) {
            if (Test-Path -LiteralPath $cand) {
                $SolcMethod = 'node_modules_solcjs_fallback'
                $SolcExecutable = $cand
                $candVer = Invoke-NativeCommand -FilePath $cand -Arguments @('--version') -WorkingDirectory $RepoRoot
                if ($candVer.ExitCode -eq 0) {
                    $ResolvedSolcVersion = $candVer.Output.Trim()
                }
                $SolcFallbackNotes.Add("Using fallback solcjs from node_modules: $cand")
                break
            }
        }

        if (-not $SolcExecutable) {
            if ($env:LOCALAPPDATA) {
                $hhWasmList = Join-Path $env:LOCALAPPDATA 'hardhat-nodejs\Cache\compilers-v3\wasm\list.json'
                if (Test-Path -LiteralPath $hhWasmList) {
                    $SolcFallbackNotes.Add("Hardhat WASM compiler list present at $hhWasmList, but no native/solcjs binary was found in node_modules for --solc.")
                }
            }
            $Errors.Add($detail)
        }
    }
} else {
    $Errors.Add("solc-select executable not found at $VenvSolcSelect")
}

# Build Slither arguments (read-only on target .sol; do not write artifacts into contracts/)
$SolcArgParts = New-Object System.Collections.Generic.List[string]
if ($OptimizerEnabled) {
    $SolcArgParts.Add('--optimize')
    if ($OptimizerRuns -gt 0) {
        $SolcArgParts.Add("--optimize-runs $OptimizerRuns")
    }
}
if ($EvmVersion) {
    $SolcArgParts.Add("--evm-version $EvmVersion")
}
$SolcArgsJoined = $SolcArgParts -join ' '

$EnvironmentData = [ordered]@{
    capturedAt          = (Get-Date).ToUniversalTime().ToString('o')
    repoRoot            = $RepoRoot
    outDir              = $OutDirFull
    venvDir             = $VenvDir
    venvCreated         = $VenvCreated
    pipInstallRan       = $PipInstallRan
    pythonVersion       = $VenvPythonVersion
    slitherVersion      = $SlitherVersion
    solcSelectVersion   = $SolcSelectVersion
    installedPackages   = $InstalledPackages
    hardhatVersion      = $HardhatVersion
    compilerConfig      = [ordered]@{
        targetSolcVersion = $TargetSolcVersion
        resolvedSolcVersion = $ResolvedSolcVersion
        solcMethod        = $SolcMethod
        solcExecutable    = $SolcExecutable
        optimizerEnabled  = $OptimizerEnabled
        optimizerRuns     = $OptimizerRuns
        viaIR             = $ViaIR
        evmVersion        = if ($EvmVersion) { $EvmVersion } else { 'solc-default' }
        slitherSolcArgs   = $SolcArgsJoined
        fallbackNotes     = @($SolcFallbackNotes)
    }
    contracts           = [ordered]@{
        primary = [ordered]@{
            path   = $PrimaryRel
            sha256 = $ContractSha256
            role   = 'primary_evaluation_target'
        }
        mutant  = [ordered]@{
            path   = $MutantRel
            sha256 = $MutantSha256
            role   = 'control_not_primary_evaluation_target'
        }
    }
}
Write-JsonFile -Path (Join-Path $OutDirFull 'environment.json') -Data $EnvironmentData

# Step 3: Run Slither on primary contract and mutant reference contract
$PrimaryJsonPath = Join-Path $RawDir 'slither.json'
$PrimaryTxtPath = Join-Path $RawDir 'slither.txt'
$HumanSummaryPath = Join-Path $RawDir 'printers-human-summary.txt'
$MutantJsonPath = Join-Path $RawDir 'slither-mutant.json'
$MutantTxtPath = Join-Path $RawDir 'slither-mutant.txt'

$PrimaryExitCode = $null
$PrimaryFindingsCount = $null
$PrimarySucceeded = $false
$HumanSummaryExitCode = $null
$MutantExitCode = $null
$MutantFindingsCount = $null
$MutantSucceeded = $false

function Build-SlitherArgs {
    param(
        [Parameter(Mandatory = $true)][string]$TargetSol,
        [Parameter(Mandatory = $false)][string]$JsonOut = '',
        [Parameter(Mandatory = $false)][string]$Printer = ''
    )
    $list = New-Object System.Collections.Generic.List[string]
    $list.Add($TargetSol)
    if ($SolcExecutable) {
        $list.Add('--solc')
        $list.Add($SolcExecutable)
    }
    if ($SolcArgsJoined) {
        $list.Add("--solc-args=$SolcArgsJoined")
    }
    if ($JsonOut) {
        $list.Add('--json')
        $list.Add($JsonOut)
    }
    if ($Printer) {
        $list.Add('--print')
        $list.Add($Printer)
    }
    return $list.ToArray()
}

if ((Test-Path -LiteralPath $VenvSlither) -and $SolcExecutable) {
    # 3a. Primary contract JSON + text output
    if (Test-Path -LiteralPath $PrimaryPath) {
        $argsPrimary = Build-SlitherArgs -TargetSol $PrimaryRel -JsonOut $PrimaryJsonPath
        $resPrimary = Invoke-NativeCommand -FilePath $VenvSlither -Arguments $argsPrimary -WorkingDirectory $RepoRoot
        $PrimaryExitCode = $resPrimary.ExitCode
        Write-Utf8File -Path $PrimaryTxtPath -Content ($resPrimary.Output + "`n")

        $checkPrimary = Test-SlitherJsonResult -JsonPath $PrimaryJsonPath
        if ($checkPrimary.Valid) {
            $PrimarySucceeded = $true
            $PrimaryFindingsCount = $checkPrimary.FindingsCount
        } else {
            $Errors.Add("Primary Slither run failed (exit=$PrimaryExitCode): $($checkPrimary.ErrorMessage)")
        }

        # 3b. Human summary printer
        $argsHuman = Build-SlitherArgs -TargetSol $PrimaryRel -Printer 'human-summary'
        $resHuman = Invoke-NativeCommand -FilePath $VenvSlither -Arguments $argsHuman -WorkingDirectory $RepoRoot
        $HumanSummaryExitCode = $resHuman.ExitCode
        Write-Utf8File -Path $HumanSummaryPath -Content ($resHuman.Output + "`n")
        if ($resHuman.ExitCode -ne 0 -and $resHuman.Output -notmatch 'ResearchLicenseRegistryV2') {
            $Errors.Add("Slither human-summary printer failed (exit=$HumanSummaryExitCode)")
        }
    }

    # 3c. Control / mutation contract (not primary evaluation target)
    if (Test-Path -LiteralPath $MutantPath) {
        $argsMutant = Build-SlitherArgs -TargetSol $MutantRel -JsonOut $MutantJsonPath
        $resMutant = Invoke-NativeCommand -FilePath $VenvSlither -Arguments $argsMutant -WorkingDirectory $RepoRoot
        $MutantExitCode = $resMutant.ExitCode
        $mutantHeader = "# NOTE: Control/mutation fixture ($MutantRel) — NOT the primary evaluation target.`n"
        Write-Utf8File -Path $MutantTxtPath -Content ($mutantHeader + $resMutant.Output + "`n")

        $checkMutant = Test-SlitherJsonResult -JsonPath $MutantJsonPath
        if ($checkMutant.Valid) {
            $MutantSucceeded = $true
            $MutantFindingsCount = $checkMutant.FindingsCount
        } else {
            $Errors.Add("Mutant control Slither run failed (exit=$MutantExitCode): $($checkMutant.ErrorMessage)")
        }
    }
} else {
    $Errors.Add("Skipping Slither execution because slither ($VenvSlither) or solc ($SolcExecutable) is unavailable.")
}

# Step 4: Run report generator, write result.json and checksums.json
$ReportExitCode = $null
$ReportSucceeded = $false
if ($PrimarySucceeded -and (Test-Path -LiteralPath $ReportScriptPath)) {
    $repRes = Invoke-NativeCommand -FilePath 'python' -Arguments @($ReportScriptPath, $OutDirFull) -WorkingDirectory $RepoRoot
    $ReportExitCode = $repRes.ExitCode
    if ($repRes.ExitCode -eq 0) {
        $ReportSucceeded = $true
    } else {
        $Errors.Add("e11-report.py failed (exit=$($repRes.ExitCode)): $($repRes.Output)")
    }
} elseif (-not (Test-Path -LiteralPath $ReportScriptPath)) {
    $Errors.Add("Report script not found: $ReportScriptPath")
}

$EndedAt = (Get-Date).ToUniversalTime().ToString('o')
$State = if ($Errors.Count -eq 0 -and $PrimarySucceeded -and $ReportSucceeded) { 'COMPLETED' } else { 'FAILED' }

$ResultData = [ordered]@{
    state                = $State
    slitherVersion       = $SlitherVersion
    solcVersion          = if ($ResolvedSolcVersion) { $ResolvedSolcVersion } else { $TargetSolcVersion }
    contractSha256       = $ContractSha256
    startedAt            = $StartedAt
    endedAt              = $EndedAt
    errors               = @($Errors)
    solcMethod           = $SolcMethod
    solcFallbackNotes    = @($SolcFallbackNotes)
    primaryContract      = $PrimaryRel
    primaryExitCode      = $PrimaryExitCode
    primaryFindingsCount = $PrimaryFindingsCount
    humanSummaryExitCode = $HumanSummaryExitCode
    mutantContract       = $MutantRel
    mutantContractSha256 = $MutantSha256
    mutantRole           = 'control_not_primary_evaluation_target'
    mutantExitCode       = $MutantExitCode
    mutantFindingsCount  = $MutantFindingsCount
    reportExitCode       = $ReportExitCode
}
Write-JsonFile -Path (Join-Path $OutDirFull 'result.json') -Data $ResultData

# Compute SHA-256 checksums for all files under OutDir (excluding checksums.json)
$ChecksumsPath = Join-Path $OutDirFull 'checksums.json'
$Checksums = [ordered]@{}
$allFiles = Get-ChildItem -LiteralPath $OutDirFull -Recurse -File | Sort-Object -Property FullName
foreach ($f in $allFiles) {
    if ($f.FullName -ieq $ChecksumsPath) {
        continue
    }
    $rel = $f.FullName.Substring($OutDirFull.Length).TrimStart('\', '/').Replace('\', '/')
    $Checksums[$rel] = Get-FileSha256 -Path $f.FullName
}
Write-JsonFile -Path $ChecksumsPath -Data $Checksums

if ($State -eq 'COMPLETED') {
    Write-Output "E11_SLITHER COMPLETED findings=$PrimaryFindingsCount mutantFindings=$MutantFindingsCount outDir=$OutDirFull"
    exit 0
} else {
    Write-Error ("E11_SLITHER FAILED: " + ($Errors -join '; '))
    exit 1
}
