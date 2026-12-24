"""
Per-computer preferences: language and colour theme.

They are stored with QSettings (on Windows, in the registry under
HKEY_CURRENT_USER\\Software\\EyeClinic), so they survive restarts and are
not part of the database or the project folder.
"""

from PyQt6.QtCore import QSettings

LANGUAGES = {
    "en": "English",
    "ar": "العربية",
}

THEMES = ("light", "dark")


def _settings():

    return QSettings("EyeClinic", "Clinic")


def get_language():

    try:
        value = str(_settings().value("language", "en"))
    except Exception:
        return "en"

    return value if value in LANGUAGES else "en"


def set_language(code):

    if code in LANGUAGES:
        _settings().setValue("language", code)
        _settings().sync()


def get_theme():

    try:
        value = str(_settings().value("theme", "light"))
    except Exception:
        return "light"

    return value if value in THEMES else "light"


def set_theme(name):

    if name in THEMES:
        _settings().setValue("theme", name)
        _settings().sync()


def is_rtl():

    return get_language() == "ar"


def is_dark():

    return get_theme() == "dark"


def restart_program():

    """Start the program again and close this copy."""

    import subprocess
    import sys

    from PyQt6.QtWidgets import QApplication

    subprocess.Popen([sys.executable] + sys.argv)

    QApplication.quit()


# ======================================================
# Automatic backup (per computer)
# ======================================================

def get_auto_backup():

    """(enabled, folder, keep) for the backup made when the program closes."""

    s = _settings()

    try:
        enabled = str(s.value("auto_backup", "false")).lower() == "true"
        folder = str(s.value("auto_backup_folder", ""))
        keep = int(s.value("auto_backup_keep", 14))
    except Exception:
        return False, "", 14

    return enabled, folder, max(1, keep)


def set_auto_backup(enabled, folder, keep):

    s = _settings()

    s.setValue("auto_backup", "true" if enabled else "false")
    s.setValue("auto_backup_folder", folder or "")
    s.setValue("auto_backup_keep", int(keep))
    s.sync()