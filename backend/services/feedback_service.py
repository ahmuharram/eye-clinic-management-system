"""
"Send feedback": one zip file for the developer when something goes wrong.

It holds what the person wrote, the program and Windows versions, the
tails of the log files with passwords and connection strings blanked, and a
health check of the database (which tables are missing). It never holds
.env, saved passwords, backups or patient data.
"""

import os
import platform
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

from sqlalchemy import inspect

from backend.database.db import Base
from backend.security.session import get_current_user
from backend.utils.app_config import config_dir

MAX_LOG_BYTES = 400_000

# Where the feedback goes: digits only, with the country code. Set it in the
# environment or in .env (DEVELOPER_WHATSAPP=...). Without it the program
# still creates the file and shows where it is, but opens no chat.
DEVELOPER_WHATSAPP = os.environ.get("DEVELOPER_WHATSAPP", "").strip()
# files that are never included, whatever their name
NEVER = (".env",)

_SECRETS = (
    (re.compile(r"(postgres(?:ql)?(?:\+\w+)?://[^:/\s]+:)[^@\s]+(@)", re.I), r"\1***\2"),
    (re.compile(r"(pass(?:word|wd)?\s*[=:]\s*)\S+", re.I), r"\1***"),
    (re.compile(r"(secret|token|api[_-]?key)(\s*[=:]\s*)\S+", re.I), r"\1\2***"),
)


def redact(text):

    for pattern, replacement in _SECRETS:
        text = pattern.sub(replacement, text)

    return text


def _log_files():

    roots = [config_dir()]

    project = Path(__file__).resolve().parents[2]

    for folder in (project / "logs", config_dir() / "logs"):
        if folder.is_dir():
            roots.append(folder)

    seen, found = set(), []

    for root in roots:
        for path in sorted(root.glob("*.log*")):
            if path.name in NEVER or path in seen or not path.is_file():
                continue
            seen.add(path)
            found.append(path)

    return found


def _tail(path):

    size = path.stat().st_size

    with open(path, "rb") as handle:
        if size > MAX_LOG_BYTES:
            handle.seek(size - MAX_LOG_BYTES)
        data = handle.read()

    return redact(data.decode("utf-8", errors="replace"))


def health_report(db):

    """Plain text: is the database reachable and are all tables there."""

    lines = []

    try:
        existing = set(inspect(db.get_bind()).get_table_names())
    except Exception as error:
        return f"Database check failed: {error}"

    wanted = set(Base.metadata.tables)

    missing = sorted(wanted - existing)

    lines.append(f"Tables the program expects: {len(wanted)}")
    lines.append(f"Tables found in the database: {len(wanted & existing)}")

    if missing:
        lines.append("MISSING tables (a SQL file was probably not run): "
                     + ", ".join(missing))
    else:
        lines.append("No table is missing.")

    return "\n".join(lines)


def whatsapp_url(description, zip_path):

    """
    wa.me link to the developer with a short message already typed, or ""
    when no developer number is set.
    """

    if not DEVELOPER_WHATSAPP:
        return ""

    from urllib.parse import quote

    user = get_current_user()
    who = getattr(user, "username", "-")

    text = (f"EyeClinic feedback from {who}\n"
            f"{(description or '').strip()[:300]}\n\n"
            f"The file is on my Desktop: {Path(zip_path).name}\n"
            f"(I am attaching it now.)")

    return f"https://wa.me/{DEVELOPER_WHATSAPP}?text={quote(text)}"


def make_bundle(db, description, folder=None):

    """Writes the zip and returns its path."""

    folder = Path(folder) if folder else Path.home() / "Desktop"

    if not folder.is_dir():
        folder = Path.home()

    user = get_current_user()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    path = folder / f"EyeClinic-feedback-{stamp}.zip"

    info = [
        f"Time: {datetime.now():%Y-%m-%d %H:%M:%S}",
        f"User: {getattr(user, 'username', '-')} "
        f"({getattr(user, 'role', '-')})",
        f"Computer: {platform.node()}",
        f"Windows/OS: {platform.platform()}",
        f"Python: {sys.version.split()[0]}",
    ]

    try:
        from PyQt6.QtCore import PYQT_VERSION_STR
        info.append(f"PyQt6: {PYQT_VERSION_STR}")
    except Exception:
        pass

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:

        bundle.writestr(
            "what_happened.txt",
            (description or "").strip() + "\n\n" + "\n".join(info))

        bundle.writestr("database_check.txt", health_report(db))

        for log in _log_files():
            try:
                bundle.writestr(f"logs/{log.name}", _tail(log))
            except OSError:
                continue

    return str(path)
