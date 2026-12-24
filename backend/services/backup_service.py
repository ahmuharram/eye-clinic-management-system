"""
Database backup and restore (PostgreSQL).

Uses PostgreSQL's own tools:

    pg_dump     writes the backup file   (custom format, compressed)
    pg_restore  reads it back

The database password is handed to them through the PGPASSWORD
environment variable, never on the command line, so it cannot show up
in a process list or in the logs.
"""

import glob
import logging
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from backend.database import db as database
from backend.security.authorization import requires
from backend.services.audit_service import log_action

logger = logging.getLogger(__name__)

EXTENSION = ".backup"
TIMEOUT_SECONDS = 15 * 60
KEEP_SAFETY_COPIES = 5


class BackupError(Exception):
    """A backup or restore problem with a message fit to show the user."""


# ======================================================
# FINDING THE TOOLS
# ======================================================

def _version_of(path):

    numbers = re.findall(r"\d+", str(Path(path).parent.parent.name))

    return tuple(int(n) for n in numbers) or (0,)


def find_pg_tool(name):

    """
    Full path of pg_dump / pg_restore, or raise BackupError.

    Looked up in this order: the PG_BIN_DIR setting in .env, the PATH,
    then the usual Windows install folders (the newest version wins,
    because pg_dump must not be older than the server).
    """

    exe = name + (".exe" if os.name == "nt" else "")

    folder = os.getenv("PG_BIN_DIR")

    if folder and (Path(folder) / exe).is_file():
        return str(Path(folder) / exe)

    on_path = shutil.which(name)

    if on_path:
        return on_path

    patterns = []

    for root in (
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    ):
        patterns.append(os.path.join(root, "PostgreSQL", "*", "bin", exe))
        patterns.append(os.path.join(root, "pgAdmin 4", "runtime", exe))

    found = []

    for pattern in patterns:
        found.extend(glob.glob(pattern))

    if found:
        return max(found, key=_version_of)

    raise BackupError(
        f"{name} was not found. Install PostgreSQL's command line tools, "
        f"or add  PG_BIN_DIR=C:\\Program Files\\PostgreSQL\\<version>\\bin  "
        f"to your .env file."
    )


# ======================================================
# RUNNING THEM
# ======================================================

def _connection():

    url = database.engine.url

    if not url.drivername.startswith("postgresql"):
        raise BackupError(
            "Backup and restore only work with a PostgreSQL database."
        )

    return url


def _run(arguments):

    url = _connection()

    env = os.environ.copy()

    if url.password:
        env["PGPASSWORD"] = url.password

    extra = {}

    if os.name == "nt":
        extra["creationflags"] = subprocess.CREATE_NO_WINDOW

    try:
        result = subprocess.run(
            arguments,
            env=env,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=TIMEOUT_SECONDS,
            **extra
        )

    except subprocess.TimeoutExpired:
        raise BackupError("The operation took too long and was stopped.")

    except OSError as error:
        raise BackupError(f"Could not start {arguments[0]}: {error}")

    if result.returncode != 0:

        message = (result.stderr or "").strip().splitlines()

        logger.error("%s failed: %s", arguments[0], result.stderr)

        raise BackupError(
            "\n".join(message[-4:]) or f"{arguments[0]} failed."
        )

    return result


def _connection_arguments():

    url = _connection()

    arguments = ["-h", str(url.host or "localhost")]

    if url.port:
        arguments += ["-p", str(url.port)]

    arguments += ["-U", str(url.username)]

    return arguments, url.database


# ======================================================
# FILES
# ======================================================

def default_backup_dir():

    folder = Path.home() / "EyeClinic Backups"

    folder.mkdir(parents=True, exist_ok=True)

    return folder


def suggested_file_name(prefix="eyeclinic"):

    return f"{prefix}_{datetime.now():%Y-%m-%d_%H-%M-%S}{EXTENSION}"


def _dump(file_path):

    """Write a backup file (no permission check; internal)."""

    file_path = Path(file_path)

    if file_path.suffix.lower() != EXTENSION:
        file_path = file_path.with_suffix(EXTENSION)

    file_path.parent.mkdir(parents=True, exist_ok=True)

    arguments, name = _connection_arguments()

    tool = find_pg_tool("pg_dump")

    _run(
        [tool, *arguments, "-Fc", "--no-owner", "--no-privileges",
         "-f", str(file_path), name]
    )

    if not file_path.is_file() or file_path.stat().st_size == 0:
        raise BackupError("The backup file was not created.")

    return file_path


def _audit(db, action, details):

    """The audit entry must never make a backup or restore fail."""

    try:
        log_action(db, action, "database", None, details)
        db.commit()

    except Exception:
        db.rollback()
        logger.exception("Could not write the audit entry %s", action)


def _prune(folder, pattern, keep):

    files = sorted(Path(folder).glob(pattern), key=lambda p: p.name)

    for old in files[:-keep] if keep > 0 else []:

        try:
            old.unlink()

        except OSError:
            logger.warning("Could not delete old backup %s", old)


# ======================================================
# PUBLIC FUNCTIONS
# ======================================================

@requires("settings.backup")
def create_backup(db, file_path):

    """Back up the database to file_path. Returns the final Path."""

    path = _dump(file_path)

    _audit(db, "DATABASE_BACKUP", path.name)

    return path


@requires("settings.backup")
def auto_backup(db, folder, keep=14):

    """
    The automatic backup: a dated file in `folder`; only the newest
    `keep` automatic files are kept.
    """

    folder = Path(folder)

    path = _dump(folder / suggested_file_name("auto"))

    _prune(folder, "auto_*" + EXTENSION, max(1, int(keep)))

    _audit(db, "DATABASE_BACKUP_AUTO", path.name)

    return path


def check_backup_file(file_path):

    """Raise BackupError unless the file is a readable backup."""

    file_path = Path(file_path)

    if not file_path.is_file():
        raise BackupError("That backup file does not exist.")

    try:
        _run([find_pg_tool("pg_restore"), "--list", str(file_path)])

    except BackupError:
        raise BackupError(
            "This file is not a valid backup made by this program."
        )


@requires("settings.restore")
def restore_backup(db, file_path):

    """
    Replace ALL current data with the contents of the backup.

    1. the file is checked,
    2. the current data is saved to a safety copy (before_restore_*),
    3. everything is restored in ONE transaction, so if anything goes
       wrong the current data is left exactly as it was.

    Returns the Path of the safety copy.
    """

    file_path = Path(file_path)

    check_backup_file(file_path)

    safety_dir = default_backup_dir()

    safety = _dump(safety_dir / suggested_file_name("before_restore"))

    _prune(safety_dir, "before_restore_*" + EXTENSION, KEEP_SAFETY_COPIES)

    # Let go of every open connection so nothing blocks the restore
    db.close()
    database.engine.dispose()

    arguments, name = _connection_arguments()

    _run(
        [find_pg_tool("pg_restore"), *arguments,
         "--clean", "--if-exists", "--no-owner", "--no-privileges",
         "--single-transaction", "-d", name, str(file_path)]
    )

    database.engine.dispose()

    fresh = database.SessionLocal()

    try:
        _audit(fresh, "DATABASE_RESTORE", file_path.name)

    finally:
        fresh.close()

    return safety


def run_scheduled_backup(folder, keep=30):

    """
    For a scheduled job on the server computer (see scripts/backup_database.py).
    There is no signed-in user there, so no permission check; the file is
    named  daily_<date>.backup  and only the newest `keep` are kept.
    """

    folder = Path(folder)

    path = _dump(folder / suggested_file_name("daily"))

    _prune(folder, "daily_*" + EXTENSION, max(1, int(keep)))

    return path
