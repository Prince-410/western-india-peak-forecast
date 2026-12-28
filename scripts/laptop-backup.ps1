# Backup for the two things that can fail. Four times a day, Windows checks GitHub:
#   - Is yesterday's official report missing? Then this computer fetches it from Grid-India and
#     sends it. This needs an Indian internet connection.
#   - Is tonight's forecast not public, with no run in line to make it? Then it starts one on GitHub.
# Needs a signed-in GitHub CLI (gh). A check that Windows misses is made up when the computer wakes.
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
    Description = "Sends the daily report and starts the forecast run on GitHub, if either is missing."
    Action      = New-ScheduledTaskAction -Execute $python -Argument "-m peakcast.cli laptop" -WorkingDirectory $root
    Trigger     = "15:00", "18:45", "20:15", "22:15" | ForEach-Object { New-ScheduledTaskTrigger -Daily -At $_ }
    Settings    = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable `
        -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
}
Register-ScheduledTask @task -Force | Select-Object TaskName, State
