# Backup for the Mumbai relay. Twice a day, Windows checks whether GitHub already has yesterday's
# official report. Only if it does not, this computer fetches the report from Grid-India and sends
# it. Needs an Indian internet connection and a signed-in GitHub CLI (gh).
#
# Set up once:  powershell -ExecutionPolicy Bypass -File scripts\laptop-backup.ps1
# Remove:       Unregister-ScheduledTask -TaskName "Peak forecast backup"
# What it did:  build\laptop.log

$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$python = Join-Path $root ".venv\Scripts\pythonw.exe" # pythonw opens no window
if (-not (Test-Path $python)) { throw "Not found: $python" }

$task = @{
    TaskName    = "Peak forecast backup"
    Description = "Sends Grid-India's daily report to GitHub if the relay could not."
    Action      = New-ScheduledTaskAction -Execute $python -Argument "-m peakcast.cli laptop" -WorkingDirectory $root
    Trigger     = @((New-ScheduledTaskTrigger -Daily -At "15:00"), (New-ScheduledTaskTrigger -Daily -At "18:45"))
    Settings    = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
}
Register-ScheduledTask @task -Force | Select-Object TaskName, State
