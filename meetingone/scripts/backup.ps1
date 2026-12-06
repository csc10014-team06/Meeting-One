# Back up the MeetingOne data (database via SQLite's online backup + var/meetings + var/voice) into a dated folder,
# keeping the newest BACKUP_KEEP copies (D16). Safe while the server runs. Extra arguments go to backend.backup:
#   powershell -ExecutionPolicy Bypass -File meetingone\scripts\backup.ps1            make a copy
#   powershell -ExecutionPolicy Bypass -File meetingone\scripts\backup.ps1 --list     list copies
#   ... backup.ps1 --restore <copy> --to <data dir> [--force]                         (stop the server first)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)          # meetingone/
.\.venv\Scripts\python -m backend.backup @args
exit $LASTEXITCODE
