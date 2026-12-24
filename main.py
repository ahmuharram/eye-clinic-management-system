import logging
import os
import sys
import traceback
from PyQt6.QtWidgets import QApplication, QMessageBox
from backend.logging_config import setup_logging
from backend.utils import app_config
from backend.utils.paths import resource_path
from backend.version import __version__
from frontend import i18n
from frontend.widgets.theme import app_palette, themed_qss

# also correct inside the installed (.exe) program
STYLE_FILE = resource_path("frontend/resources/style.qss")

logger = logging.getLogger(__name__)

_showing_error = False


def _is_connection_error(exc_type, exc):

    from sqlalchemy.exc import DBAPIError

    return (
        issubclass(exc_type, DBAPIError)
        and getattr(exc, "connection_invalidated", False)
    ) or "could not connect" in str(exc).lower() or (
        "server closed the connection" in str(exc).lower()
    ) or "timeout expired" in str(exc).lower()


def show_unhandled_error(exc_type, exc, tb):

    """
    Without this, an error inside a button handler makes PyQt close the
    whole program with no message. Now the error is logged and shown, and
    the program keeps running.
    """

    global _showing_error

    logger.error(
        "Unhandled error",
        exc_info=(exc_type, exc, tb)
    )

    traceback.print_exception(exc_type, exc, tb)

    if _showing_error:
        return

    _showing_error = True

    try:

        if _is_connection_error(exc_type, exc):

            QMessageBox.critical(
                None,
                "Connection Problem",
                "The program cannot reach the database server.\n\n"
                "Check that the server computer is on and that this "
                "computer is on the clinic network, then try again. "
                "Nothing you did was lost if it was already saved."
            )

            return

        QMessageBox.critical(
            None,
            "Unexpected error",
            f"{exc_type.__name__}: {exc}\n\n"
            f"The details were written to the log file."
        )

    finally:

        _showing_error = False


def run_auto_backup():

    """Called when the program closes: backs up if the user switched it on."""

    from backend.database.db import SessionLocal
    from backend.security.authorization import can
    from backend.services import backup_service
    from frontend.preferences import get_auto_backup

    enabled, folder, keep = get_auto_backup()

    if not enabled or not can("settings.backup"):
        return

    db = SessionLocal()

    try:
        backup_service.auto_backup(
            db, folder or backup_service.default_backup_dir(), keep
        )

    except Exception:
        logger.exception("Automatic backup failed")

    finally:
        db.close()


def _frozen():

    return bool(getattr(sys, "frozen", False))


def _prepare_installed_program():

    """The installed program has no console and cannot write to its folder."""

    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")

    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")

    # log file in AppData\EyeClinic\logs, whatever setup_logging does
    from logging.handlers import RotatingFileHandler

    folder = app_config.config_dir() / "logs"
    folder.mkdir(parents=True, exist_ok=True)

    handler = RotatingFileHandler(
        folder / "eyeclinic.log", maxBytes=2_000_000, backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    ))

    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def run_backup_command(arguments):

    """
    EyeClinic.exe --backup "D:\\ClinicBackups" 30
    Used by Windows Task Scheduler on the server computer: no window.
    """

    app_config.load_environment()

    if not arguments:
        print("Usage: EyeClinic.exe --backup <folder> [keep]")
        return 2

    keep = int(arguments[1]) if len(arguments) > 1 else 30

    from backend.services.backup_service import (
        BackupError,
        run_scheduled_backup,
    )

    try:
        path = run_scheduled_backup(arguments[0], keep)

    except BackupError as error:
        logger.error("Scheduled backup failed: %s", error)
        print(f"BACKUP FAILED: {error}")
        return 1

    logger.info("Scheduled backup saved: %s", path)
    print(f"Backup saved: {path}")
    return 0


def ensure_database_connection(force_setup=False):

    """
    Make sure this computer knows where the database is and can reach it.
    Returns False when the user gives up (the program then closes).
    """

    from frontend.windows.connection_setup_dialog import (
        ConnectionSetupDialog,
    )

    app_config.load_environment()

    message = None

    while True:

        if force_setup or not app_config.database_settings_present():

            dialog = ConnectionSetupDialog(message=message)

            if dialog.exec() != ConnectionSetupDialog.DialogCode.Accepted:
                return False

            force_setup = False

        level, text = app_config.test_current_connection()

        if level != "error":
            return True

        box = QMessageBox(
            QMessageBox.Icon.Warning, "Cannot reach the database",
            text + "\n\nWhat would you like to do?",
        )
        retry = box.addButton("Try Again", QMessageBox.ButtonRole.AcceptRole)
        change = box.addButton(
            "Change Settings", QMessageBox.ButtonRole.ActionRole
        )
        box.addButton("Quit", QMessageBox.ButtonRole.RejectRole)

        box.exec()

        clicked = box.clickedButton()

        if clicked is retry:
            continue

        if clicked is change:
            force_setup = True
            message = text
            continue

        return False


def main():

    arguments = sys.argv[1:]

    if _frozen():
        _prepare_installed_program()

    if arguments and arguments[0] == "--backup":
        sys.exit(run_backup_command(arguments[1:]))

    # The installed program already logs to %APPDATA%\EyeClinic\logs
    # (see _prepare_installed_program). Program Files is read-only.
    if not _frozen():
        setup_logging()

    logger.info("EyeClinic %s starting", __version__)

    app = QApplication(sys.argv)
    from frontend.freeze_watch import watch_whole_program
    watch_whole_program(app)

    sys.excepthook = show_unhandled_error

    # colours first, so the connection window matches the chosen theme
    app.setPalette(app_palette())

    # This must come before anything imports the database module: on a new
    # computer the settings do not exist yet.
    if not ensure_database_connection(
            force_setup="--connection-settings" in arguments):
        sys.exit(0)

    from frontend.windows.login_window import LoginWindow

    app.aboutToQuit.connect(run_auto_backup)

    # Screens refresh when another computer changes the data
    from frontend import live_updates

    live_updates.hub().start()
    app.aboutToQuit.connect(live_updates.hub().stop)

    # Colours for the chosen theme, so native widgets never clash with
    # Windows' own dark or light mode.
    app.setPalette(app_palette())

    # Arabic: right-to-left layout and the translation layer. This must
    # happen before any window is created.
    i18n.install(app)

    try:
        app.setStyleSheet(
            themed_qss(STYLE_FILE.read_text(encoding="utf-8"))
        )

    except OSError:
        logger.warning("Could not load stylesheet: %s", STYLE_FILE)

    window = LoginWindow()

    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
