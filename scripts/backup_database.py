"""
Backs up the clinic database. Run it every night on the SERVER computer
with Windows Task Scheduler (see MULTI_USER_SETUP.md).

    python scripts/backup_database.py "D:\\ClinicBackups" 30

First argument: the folder for the backups. Second (optional): how many
daily backups to keep (default 30).

Run it from the project folder so the .env file is found.
"""

import sys
from pathlib import Path

# make "backend" importable when run as  python scripts/backup_database.py
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.services.backup_service import (  # noqa: E402
    BackupError,
    run_scheduled_backup
)


def main():

    if len(sys.argv) < 2:
        print("Usage: python scripts/backup_database.py <folder> [keep]")
        return 2

    keep = int(sys.argv[2]) if len(sys.argv) > 2 else 30

    try:
        path = run_scheduled_backup(sys.argv[1], keep)

    except BackupError as error:
        print(f"BACKUP FAILED: {error}")
        return 1

    print(f"Backup saved: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
