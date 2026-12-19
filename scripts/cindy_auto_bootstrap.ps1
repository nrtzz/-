<#
.SYNOPSIS
  100% non-interactive Windows bootstrapper for Cindy Direct Ziniao MCP.
  Designed to be run directly by Cindy (or any automated shell) without hangs,
  without UAC/admin prompts, and without Node.js / Codex / Chromium downloads.
#>
param(
    [string]$InstallDir = "$env:USERPROFILE\Cindy-Ziniao-MCP",
    [string]$ZipPath = "",
    [int]$Port = 17777,
    [switch]$ForceUpdate,
    [switch]$SkipAutostart,
    [switch]$SkipStart
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Invoke-Native([string]$Exe, [string[]]$Arguments) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        & $Exe @Arguments 2>&1 | ForEach-Object {
            if ($_ -is [System.Management.Automation.ErrorRecord]) {
                $_.Exception.Message
            } else {
                $_
            }
        } | Out-Host
        return $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Invoke-NativeCapture([string]$Exe, [string[]]$Arguments) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = (& $Exe @Arguments 2>$null) -join "`n"
        return @{ Code = $LASTEXITCODE; Output = $out }
    } finally {
        $ErrorActionPreference = $prev
    }
}

function Resolve-LauncherPath([string]$Root) {
    $candidates = @(
        (Join-Path $Root "runtime\scripts\ziniao_mcp_launcher.py"),
        (Join-Path $Root "scripts\ziniao_mcp_launcher.py")
    )
    foreach ($c in $candidates) {
        if (Test-Path $c) { return $c }
    }
    return $null
}

function Expand-ZipNormalized([string]$ArchivePath, [string]$DestDir) {
    $stage = Join-Path $env:TEMP ("ziniao-stage-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Path $stage -Force | Out-Null
    try {
        Expand-Archive -Path $ArchivePath -DestinationPath $stage -Force
        $children = @(Get-ChildItem -Path $stage)
        $srcRoot = $stage
        if ($children.Count -eq 1 -and $children[0].PSIsContainer) {
            $srcRoot = $children[0].FullName
        }
        if (-not (Test-Path $DestDir)) {
            New-Item -ItemType Directory -Path $DestDir -Force | Out-Null
        }
        Get-ChildItem -Path $srcRoot -Force | ForEach-Object {
            if ($_.Name -eq ".venv") { return }
            $target = Join-Path $DestDir $_.Name
            if (Test-Path $target) {
                Remove-Item -Path $target -Recurse -Force
            }
            Copy-Item -Path $_.FullName -Destination $target -Recurse -Force
        }
    } finally {
        Remove-Item -Path $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Find-UvExe {
    $cmd = Get-Command uv -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in @(
        "$env:USERPROFILE\.local\bin\uv.exe",
        "$env:USERPROFILE\.cargo\bin\uv.exe",
        "$env:LOCALAPPDATA\uv\uv.exe"
    )) {
        if (Test-Path $p) { return $p }
    }
    return $null
}

function Find-Python311Plus {
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        try {
            $ver = & $cmd.Source -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2>$null
            if ($ver -match "^3\.(1[1-9]|[2-9][0-9])$") {
                return $cmd.Source
            }
        } catch {}
    }
    return $null
}

# ---- Step 0: Stop any already-running service before upgrading runtime files ----
$existingVenvPy = Join-Path $InstallDir ".venv\Scripts\python.exe"
$existingLauncher = Resolve-LauncherPath $InstallDir
$needExtract = $ForceUpdate -or ($ZipPath -and (Test-Path $ZipPath)) -or (-not $existingLauncher)
if ($needExtract -and (Test-Path $existingVenvPy) -and $existingLauncher) {
    $null = Invoke-NativeCapture $existingVenvPy @($existingLauncher, "stop", "--port", "$Port")
}

# ---- Step 1: Ensure package files exist (or upgrade cleanly) in $InstallDir ----
$extractedFrom = ""
if ($ZipPath -and (Test-Path $ZipPath)) {
    Expand-ZipNormalized -ArchivePath $ZipPath -DestDir $InstallDir
    $extractedFrom = $ZipPath
} elseif ($needExtract) {
    $localZip = $null
    foreach ($searchDir in @("$env:USERPROFILE\Downloads", "$env:USERPROFILE\Desktop")) {
        if (Test-Path $searchDir) {
            $found = Get-ChildItem -Path $searchDir -Filter "*Cindy*v1*.zip" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
            if (-not $found) {
                $found = Get-ChildItem -Path $searchDir -Filter "*紫鸟*.zip" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
            }
            if ($found) {
                $localZip = $found.FullName
                break
            }
        }
    }
    if ($localZip) {
        Expand-ZipNormalized -ArchivePath $localZip -DestDir $InstallDir
        $extractedFrom = $localZip
    } else {
        $tmpZip = Join-Path $env:TEMP ("ziniao-gh-" + [guid]::NewGuid().ToString("N") + ".zip")
        try {
            Invoke-WebRequest -Uri "https://github.com/nrtzz/-/archive/refs/heads/main.zip" -OutFile $tmpZip -TimeoutSec 60 -UseBasicParsing
            Expand-ZipNormalized -ArchivePath $tmpZip -DestDir $InstallDir
            $extractedFrom = "https://github.com/nrtzz/-/archive/refs/heads/main.zip"
        } finally {
            Remove-Item -Path $tmpZip -Force -ErrorAction SilentlyContinue
        }
    }
}

$launcher = Resolve-LauncherPath $InstallDir
$reqFile = Join-Path $InstallDir "requirements-ziniao-mcp.txt"
if (-not $launcher -or -not (Test-Path $reqFile)) {
    throw "Package layout incomplete under $InstallDir (missing launcher or requirements-ziniao-mcp.txt)."
}

# ---- Step 2: Ensure .venv + minimal 16 wheel dependencies ----
$venvPy = Join-Path $InstallDir ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
    $uvExe = Find-UvExe
    $sysPy = Find-Python311Plus
    if (-not $uvExe -and -not $sysPy) {
        Invoke-RestMethod -Uri "https://astral.sh/uv/install.ps1" -TimeoutSec 30 | Invoke-Expression
        $uvExe = Find-UvExe
    }
    if ($uvExe) {
        $rc = Invoke-Native $uvExe @("venv", (Join-Path $InstallDir ".venv"), "--python", "3.12")
        if ($rc -ne 0) {
            $rc = Invoke-Native $uvExe @("venv", (Join-Path $InstallDir ".venv"))
            if ($rc -ne 0) { throw "Failed to create .venv via uv (rc=$rc)." }
        }
        $rc = Invoke-Native $uvExe @("pip", "install", "--python", $venvPy, "-r", $reqFile)
        if ($rc -ne 0) {
            $rc = Invoke-Native $uvExe @("pip", "install", "--python", $venvPy, "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", "-r", $reqFile)
            if ($rc -ne 0) { throw "Failed to install dependencies via uv (rc=$rc)." }
        }
    } elseif ($sysPy) {
        $rc = Invoke-Native $sysPy @("-m", "venv", (Join-Path $InstallDir ".venv"))
        if ($rc -ne 0) { throw "Failed to create .venv via python (rc=$rc)." }
        $rc = Invoke-Native $venvPy @("-m", "pip", "install", "-r", $reqFile)
        if ($rc -ne 0) {
            $rc = Invoke-Native $venvPy @("-m", "pip", "install", "-i", "https://pypi.tuna.tsinghua.edu.cn/simple", "-r", $reqFile)
            if ($rc -ne 0) { throw "Failed to install dependencies via pip (rc=$rc)." }
        }
    } else {
        throw "Neither Python 3.11+ nor uv could be found or installed."
    }
}

# ---- Step 3: Sync ziniao-cindy-ops + all 15 platform playbooks ----
$rc = Invoke-Native $venvPy @($launcher, "install-skills")
if ($rc -ne 0) { throw "install-skills failed (rc=$rc)." }

# ---- Step 4: Register silent per-user Windows Startup autostart ----
if (-not $SkipAutostart) {
    $null = Invoke-Native $venvPy @($launcher, "install-autostart", "--port", "$Port")
}

# ---- Step 5: Check local Ziniao account (non-interactive!) ----
$accRes = Invoke-NativeCapture $venvPy @($launcher, "check-account")
$needsAccount = ($accRes.Code -ne 0)

$started = $false
$verified = $false
if (-not $needsAccount -and -not $SkipStart) {
    if ($needExtract) {
        $null = Invoke-NativeCapture $venvPy @($launcher, "stop", "--port", "$Port")
    }
    $sRc = Invoke-Native $venvPy @($launcher, "start", "--port", "$Port", "--quiet")
    if ($sRc -eq 0) {
        $started = $true
        $vRes = Invoke-NativeCapture $venvPy @($launcher, "verify", "--port", "$Port")
        $verified = ($vRes.Code -eq 0)
    }
}

$summary = [ordered]@{
    ok                   = $true
    install_dir          = $InstallDir
    source               = $extractedFrom
    python_exe           = $venvPy
    launcher             = $launcher
    mcp_url              = "http://127.0.0.1:$Port/mcp"
    needs_ziniao_account = $needsAccount
    started              = $started
    verified             = $verified
}
Write-Output "=== CINDY_AUTO_BOOTSTRAP_RESULT ==="
Write-Output ($summary | ConvertTo-Json -Depth 4)
