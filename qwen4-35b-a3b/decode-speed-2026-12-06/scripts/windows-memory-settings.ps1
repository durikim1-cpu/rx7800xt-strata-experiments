# Windows settings used in this experiment. Run in an elevated (administrator) PowerShell, then reboot.
# 1) Give the current user "Lock pages in memory" (SeLockMemoryPrivilege) so the engine can use 2 MB large pages.
# 2) Fix the page file on C: at a set size. 16 GB was enough without MTP; with MTP the server crashed until
#    the page file was 32 GB (commit limit = RAM + page file: 77.6 GB -> 93.6 GB on this 64 GB PC).
# Undo: re-apply the backup .inf with `secedit /configure`, and turn "Automatically manage paging file size" back on.

param([uint32]$PageFileMB = 32768)
$ErrorActionPreference = 'Stop'

$cs = Get-CimInstance Win32_ComputerSystem
if ($cs.AutomaticManagedPagefile) { Set-CimInstance -InputObject $cs -Property @{ AutomaticManagedPagefile = $false } }
$pf = Get-CimInstance Win32_PageFileSetting | Where-Object { $_.Name -like 'C:*' }
if ($pf) { Set-CimInstance -InputObject $pf -Property @{ InitialSize = $PageFileMB; MaximumSize = $PageFileMB } }
else { New-CimInstance -ClassName Win32_PageFileSetting -Property @{ Name = 'C:\pagefile.sys'; InitialSize = $PageFileMB; MaximumSize = $PageFileMB } | Out-Null }
Write-Host "Page file: C:\pagefile.sys fixed at $PageFileMB MB"

$sid = ([System.Security.Principal.WindowsIdentity]::GetCurrent()).User.Value
$backup = Join-Path $PSScriptRoot 'user-rights-backup.inf'
$cfg = Join-Path $env:TEMP 'secpol-lockmem.inf'
secedit /export /cfg $backup /areas USER_RIGHTS | Out-Null
$lines = Get-Content $backup
$found = $false
$out = foreach ($l in $lines) {
    if ($l -match '^SeLockMemoryPrivilege\s*=') {
        $found = $true
        if ($l -notmatch [regex]::Escape($sid)) { "$l,*$sid" } else { $l }
    } else { $l }
}
if (-not $found) {
    $out = foreach ($l in $out) { $l; if ($l -match '^\[Privilege Rights\]') { "SeLockMemoryPrivilege = *$sid" } }
}
$out | Set-Content -Encoding Unicode $cfg
secedit /configure /db (Join-Path $env:TEMP 'secpol-lockmem.sdb') /cfg $cfg /areas USER_RIGHTS | Out-Null
Write-Host "Lock pages in memory granted to the current user (backup: $backup). Reboot to apply."
