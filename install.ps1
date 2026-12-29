# Puts Agent Desk on the desktop and in the Start menu, and opens it at each sign-in to Windows. Run once.
# Take it off again:  powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Remove
param([switch]$Remove)
$ErrorActionPreference = 'Stop'
$set = Join-Path $PSScriptRoot 'settings.json'
$name = if (Test-Path $set) { (Get-Content -Raw $set | ConvertFrom-Json).app }
if (-not $name) { $name = 'Agent Desk' }
$open = "`"$(Join-Path $PSScriptRoot 'server.py')`" --open"
if (-not $Remove) {
    $py = & py -3 -c "import sys, os; print(os.path.join(sys.base_prefix, 'pythonw.exe') if sys.version_info >= (3, 12) else '')"
    if (-not $py) { throw 'Agent Desk needs Python 3.12 or newer: https://www.python.org/downloads/' }
}
$sh = New-Object -ComObject WScript.Shell
foreach ($dir in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    $f = Join-Path $dir "$name.lnk"
    if ($Remove) { Remove-Item -LiteralPath $f -ErrorAction SilentlyContinue; continue }
    $l = $sh.CreateShortcut($f)
    $l.TargetPath = $py; $l.Arguments = $open; $l.WorkingDirectory = $PSScriptRoot
    $l.IconLocation = (Join-Path $PSScriptRoot 'desk.ico'); $l.Description = 'All your AI agents in one place'
    $l.Save()
}
if ($Remove) { Unregister-ScheduledTask -TaskName $name -Confirm:$false -ErrorAction SilentlyContinue; return }
# A task, not the Startup folder: Windows gets to that one minutes after sign-in.
$me = "$env:USERDOMAIN\$env:USERNAME"
Register-ScheduledTask -TaskName $name -Force -Description "Opens $name when you sign in." `
    -Action (New-ScheduledTaskAction -Execute $py -Argument $open -WorkingDirectory $PSScriptRoot) `
    -Trigger (New-ScheduledTaskTrigger -AtLogOn -User $me) `
    -Principal (New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited) `
    -Settings (New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::Zero) -Priority 5) | Out-Null
Start-ScheduledTask -TaskName $name
Write-Output "$name is on."
