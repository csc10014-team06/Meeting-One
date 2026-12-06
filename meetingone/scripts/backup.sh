#!/usr/bin/env bash
# Back up the MeetingOne data (database via SQLite's online backup + var/meetings + var/voice) into a dated folder,
# keeping the newest BACKUP_KEEP copies (D16). Safe while the server runs. Extra arguments go to backend.backup:
#   bash meetingone/scripts/backup.sh            make a copy
#   bash meetingone/scripts/backup.sh --list     list copies
#   bash meetingone/scripts/backup.sh --restore <copy> --to <data dir> [--force]   (stop the server first)
# Daily at 02:00 with cron:  0 2 * * * bash /path/to/meetingone/scripts/backup.sh >> /tmp/meetingone-backup.log 2>&1
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/python -m backend.backup "$@"
