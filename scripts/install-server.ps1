<#
.SYNOPSIS
  Installs CapitalCAD on a Windows server/PC as a locked-down background task.

.DESCRIPTION
  - Copies the application to $InstallDir (default C:\CapitalCAD)
  - Locks down folder permissions: only Administrators, SYSTEM and the NETWORK SERVICE account
    (which runs the CAD) can access it; ordinary users on this PC cannot read the database
  - Creates config.ini with your allowed networks
  - Adds a Windows Firewall rule allowing the CAD port ONLY from your PD subnets
  - Registers a startup task that runs the CAD as NETWORK SERVICE (least privilege) and restarts it on failure

  Easiest: double-click INSTALL-ON-SERVER.bat in the CapitalCAD folder (it asks for administrator
  permission and runs this script). Or, from an elevated PowerShell prompt in that folder:
    Set-ExecutionPolicy -Scope Process Bypass
    .\scripts\install-server.ps1 -AllowedSubnets 10.20.30.0/24,10.20.31.0/24

  Test on a non-production PC first.

.PARAMETER AllowedSubnets
  Networks allowed to reach the CAD (dispatch PCs, PD desk PCs, MDT VPN address pool).
#>
#Requires -RunAsAdministrator
param(
    [string[]]$AllowedSubnets,
    [string]$InstallDir = "C:\CapitalCAD",
    [int]$Port = 8443,
    [string]$TaskName = "CapitalCAD"
)
$ErrorActionPreference = "Stop"
$Source = Split-Path -Parent $PSScriptRoot

Write-Host "== CapitalCAD installer ==" -ForegroundColor Cyan

# --- 1. Python (must be installed for ALL users so the service account can run it) --------------
$python = $null
foreach ($cand in @("py", "python")) {
    $cmd = Get-Command $cand -ErrorAction SilentlyContinue
    if ($cmd) {
        try {
            $exe = if ($cand -eq "py") { & py -3 -c "import sys; print(sys.executable)" } else { & python -c "import sys; print(sys.executable)" }
            if ($exe) { $python = $exe.Trim(); break }
        } catch { }
    }
}
if (-not $python) { throw "Python 3.10+ not found. Install it from python.org with 'Install for all users' and 'Add to PATH'." }
$ver = & $python -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]"3.10") { throw "Python $ver found; 3.10 or newer is required." }
if ($python -like "$env:SystemDrive\Users\*") {
    throw "Python is installed per-user ($python). Reinstall Python with 'Install for all users' (Program Files) so the service account can run it."
}
Write-Host "Python $ver : $python"

# --- Which networks may connect (suggest this server's own network) ------------------------------
if (-not $AllowedSubnets) {
    $ipObj = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } | Select-Object -First 1
    $suggest = if ($ipObj) { ($ipObj.IPAddress.Split(".")[0..2] -join ".") + ".0/24" } else { "" }
    Write-Host ""
    Write-Host "Which networks may use CapitalCAD? Include the dispatch computers and the MDT/VPN range." -ForegroundColor Cyan
    Write-Host "Press Enter to accept the suggestion in [brackets], or type ranges separated by commas."
    $ans = Read-Host "Allowed networks [$suggest]"
    if (-not $ans) { $ans = $suggest }
    $AllowedSubnets = @($ans.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ })
    if (-not $AllowedSubnets) { throw "At least one network range is needed (for example 10.20.30.0/24)." }
}

# --- 2. Copy application files ------------------------------------------------------------------
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
foreach ($d in @("cad", "static", "docs", "scripts")) {
    robocopy (Join-Path $Source $d) (Join-Path $InstallDir $d) /MIR /NFL /NDL /NJH /NJS /XD __pycache__ | Out-Null
}
foreach ($f in @("manage.py", "config.example.ini", "README.md")) {
    Copy-Item (Join-Path $Source $f) $InstallDir -Force
}
$data = Join-Path $InstallDir "data"
New-Item -ItemType Directory -Force -Path $data, (Join-Path $data "backups"), (Join-Path $data "logs") | Out-Null

# --- 3. Settings are created by the guided setup at the end -------------------------------------
$cfg = Join-Path $InstallDir "config.ini"

# --- 4. Permissions (SIDs avoid problems on non-English Windows) -----------------------------------
# S-1-5-32-544 Administrators, S-1-5-18 SYSTEM, S-1-5-20 NETWORK SERVICE
& icacls $InstallDir /inheritance:r /grant:r "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F" "*S-1-5-20:(OI)(CI)RX" | Out-Null
& icacls $data /grant:r "*S-1-5-20:(OI)(CI)M" | Out-Null
Write-Host "Permissions set: only Administrators, SYSTEM and NETWORK SERVICE can access $InstallDir."

# --- 5. Firewall: only from PD subnets, only on domain/private networks -----------------------------
Get-NetFirewallRule -DisplayName "CapitalCAD (HTTPS)" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName "CapitalCAD (HTTPS)" -Direction Inbound -Protocol TCP -LocalPort $Port `
    -RemoteAddress $AllowedSubnets -Action Allow -Profile Domain, Private | Out-Null
Write-Host "Firewall: TCP $Port allowed only from $($AllowedSubnets -join ', ')."

# --- 6. Startup task running as NETWORK SERVICE ----------------------------------------------------
$action = New-ScheduledTaskAction -Execute $python -Argument "manage.py serve" -WorkingDirectory $InstallDir
$trigger = New-ScheduledTaskTrigger -AtStartup
# Resolve NETWORK SERVICE by its well-known SID so this works on any Windows language.
$netSvc = (New-Object System.Security.Principal.SecurityIdentifier("S-1-5-20")).Translate([System.Security.Principal.NTAccount]).Value
$principal = New-ScheduledTaskPrincipal -UserId $netSvc -LogonType ServiceAccount -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal `
    -Settings $settings -Description "CapitalCAD server" -Force | Out-Null
Write-Host "Startup task '$TaskName' registered (runs as NETWORK SERVICE, restarts on failure)."

# --- 7. Guided setup: settings, certificate, administrator, call numbering ---------------------------
Write-Host ""
Push-Location $InstallDir
& $python manage.py setup-server --networks ($AllowedSubnets -join ",")
Pop-Location

# --- 8. Start CapitalCAD ----------------------------------------------------------------------------
$hasCert = (Test-Path (Join-Path $data "tls.crt")) -and (Test-Path (Join-Path $data "tls.key"))
if (-not $hasCert) {
    Write-Host ""
    Write-Host "CapitalCAD is installed but not started: it still needs a security certificate." -ForegroundColor Yellow
    Write-Host "When you have one, run INSTALL-ON-SERVER.bat again (your settings and data are kept)."
    return
}
Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue   # restart so new settings take effect
Start-Sleep -Seconds 2
$started = Get-Date
Start-ScheduledTask -TaskName $TaskName
Start-Sleep -Seconds 6
$log = Join-Path $data "logs\server.log"
$fresh = (Test-Path $log) -and ((Get-Item $log).LastWriteTime -ge $started)
if ($fresh -and ((Get-Content $log -Tail 5) -match "running at")) {
    Write-Host ""
    Write-Host "CapitalCAD is running. It starts by itself whenever this server restarts." -ForegroundColor Green
    Write-Host "Dispatch computers open:  https://$($env:COMPUTERNAME):$Port"
    Start-Process "https://localhost:$Port"
} else {
    Write-Host ""
    Write-Host "CapitalCAD did not start. Last lines of the log:" -ForegroundColor Yellow
    if (Test-Path $log) { Get-Content $log -Tail 15 }
}
