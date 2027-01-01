<#
================================================================================
pyEGClamUI - ClamAV Auto-Provisioner via Windows Package Manager (winget)
================================================================================
Checks if ClamAV is installed; if not, silently installs Cisco.ClamAV via winget.
Runs 100% hidden with no visible command console windows.
================================================================================
#>

$ErrorActionPreference = "SilentlyContinue"

# Check if clamscan is already installed
$ClamCandidates = @(
    "C:\Program Files\ClamAV\clamscan.exe",
    "C:\Program Files (x86)\ClamAV\clamscan.exe",
    "$env:LOCALAPPDATA\Programs\ClamAV\clamscan.exe"
)
function Test-ClamScanInstalled {
    foreach ($Cand in $ClamCandidates) {
        if (Test-Path $Cand) {
            return $true
        }
    }
    return [bool](Get-Command clamscan.exe -ErrorAction SilentlyContinue)
}

if (Test-ClamScanInstalled) {
    Exit 0
}

# Locate winget.exe (check PATH and Microsoft WindowsApps)
$WingetExe = $null
if (Get-Command winget.exe -ErrorAction SilentlyContinue) {
    $WingetExe = "winget.exe"
} else {
    $UserWinget = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\winget.exe"
    if (Test-Path $UserWinget) {
        $WingetExe = $UserWinget
    } else {
        $Resolved = Get-ChildItem -Path "$env:LOCALAPPDATA\Microsoft\WindowsApps" -Filter "winget.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
        if ($Resolved) {
            $WingetExe = $Resolved
        }
    }
}

if (-not $WingetExe) {
    Write-Error "winget.exe not found; could not auto-install ClamAV."
    Exit 1
}

# Execute silent installation of Cisco.ClamAV with fallback to ClamAV.ClamAV
& $WingetExe install --id Cisco.ClamAV -e --silent --accept-package-agreements --accept-source-agreements
Start-Sleep -Seconds 2
if (-not (Test-ClamScanInstalled)) {
    & $WingetExe install ClamAV.ClamAV --silent --accept-package-agreements --accept-source-agreements
    Start-Sleep -Seconds 2
}

if (Test-ClamScanInstalled) {
    Exit 0
}
Exit 1
