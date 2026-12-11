# Automatic startup on Windows, as a Scheduled Task.
#
#   powershell -ExecutionPolicy Bypass -File install\install-windows.ps1
#
# A Scheduled Task is used rather than a Windows Service because this program
# needs a user session for audio. A service in session 0 has no sound device.

param(
    [string]$InstallPath = "$env:LOCALAPPDATA\NetControl",
    [string]$TaskName    = "NetControl",
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

function Say($mark, $text) { Write-Host ("  {0,-6} {1}" -f $mark, $text) }

if ($Remove) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Say "ok" "Scheduled task '$TaskName' removed."
    exit 0
}

Write-Host ""
Write-Host "Net Control, Windows startup"
Write-Host ""

$python = Join-Path $InstallPath ".venv\Scripts\netcontrol.exe"
$config = Join-Path $InstallPath "config\station.toml"

if (-not (Test-Path $python)) {
    Say "stop" "Not found: $python"
    Say "" "Run the bootstrap first:  python install\bootstrap.py"
    exit 1
}
if (-not (Test-Path $config)) {
    Say "stop" "No station file at $config"
    Say "" "Run:  netcontrol init ."
    exit 1
}

# Run at logon, in the user's session, so audio devices are available. Not
# elevated: this program does not need administrator rights, and should not have
# them.
$action  = New-ScheduledTaskAction -Execute $python `
             -Argument "serve --config `"$config`"" -WorkingDirectory $InstallPath
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME
$settings = New-ScheduledTaskSettingsSet `
             -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
             -StartWhenAvailable -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
             -ExecutionTimeLimit (New-TimeSpan -Hours 0)
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME `
             -LogonType Interactive -RunLevel Limited

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger `
    -Settings $settings -Principal $principal -Force | Out-Null

Say "ok" "Scheduled task '$TaskName' registered for $env:USERNAME."
Say ""   "It starts at logon. The station comes up in whatever mode the"
Say ""   "station file names, and an operator still has to arm it."
Write-Host ""
Say ""   "Start now:   Start-ScheduledTask -TaskName $TaskName"
Say ""   "Stop:        Stop-ScheduledTask -TaskName $TaskName"
Say ""   "Remove:      .\install\install-windows.ps1 -Remove"
Write-Host ""
