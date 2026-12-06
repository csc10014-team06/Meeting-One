# Register a daily Windows Task Scheduler job that runs scripts\backup.ps1 (D18). Run ONCE on the host machine,
# by the host's owner (it changes the system's scheduled tasks). Remove it again with:
#   Unregister-ScheduledTask -TaskName "MeetingOne backup" -Confirm:$false
#   powershell -ExecutionPolicy Bypass -File meetingone\scripts\backup-schedule.ps1 [-At 02:00]
param([string]$At = "02:00")
$ErrorActionPreference = "Stop"
$script = Join-Path $PSScriptRoot "backup.ps1"
$action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
$trigger = New-ScheduledTaskTrigger -Daily -At $At
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
Register-ScheduledTask -TaskName "MeetingOne backup" -Action $action -Trigger $trigger -Settings $settings `
    -Description "Daily backup of the MeetingOne data (meetingone\scripts\backup.ps1)" -Force | Out-Null
Write-Host "Scheduled 'MeetingOne backup' daily at $At. Check the copies with: scripts\backup.ps1 --list"
