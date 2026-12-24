"""
Auto-lock: when nobody has touched the keyboard or mouse for a few minutes
the screen is covered and the signed-in user's password is asked again.
Nothing is closed or lost, the work behind is simply hidden.

  * the minutes are kept per computer (autolock.json, 0 = never lock)
  * Ctrl+L (or the Lock button) locks at once
  * wrong passwords count like at sign-in (5 wrong = 15 minute lock-out)
"""

import json
import time

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from backend.database.db import SessionLocal
from backend.services.audit_service import log_action
from backend.services.auth_service import AuthenticationError, authenticate_user
from backend.utils.app_config import config_dir

DEFAULT_MINUTES = 10
MAX_MINUTES = 240

ACTIVITY = {
    QEvent.Type.MouseMove,
    QEvent.Type.MouseButtonPress,
    QEvent.Type.KeyPress,
    QEvent.Type.Wheel,
    QEvent.Type.TouchBegin,
}


def _path():

    return config_dir() / "autolock.json"


def load_minutes():

    try:
        with open(_path(), encoding="utf-8") as handle:
            value = int(json.load(handle).get("minutes", DEFAULT_MINUTES))
    except (OSError, ValueError, TypeError, AttributeError):
        return DEFAULT_MINUTES

    return min(max(value, 0), MAX_MINUTES)


def save_minutes(minutes):

    minutes = min(max(int(minutes), 0), MAX_MINUTES)

    with open(_path(), "w", encoding="utf-8") as handle:
        json.dump({"minutes": minutes}, handle)

    return minutes


def log_event(action, user):

    db = SessionLocal()

    try:
        log_action(db, action, "user", user.id,
                   username=user.username, user_id=user.id)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


class LockDialog(QDialog):

    """Asks for the password of the signed-in user."""

    def __init__(self, user, parent=None):

        super().__init__(parent)

        self.user = user
        self.signed_out = False

        self.setWindowTitle("Locked")
        self.setModal(True)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.CustomizeWindowHint
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedWidth(380)

        layout = QVBoxLayout(self)

        title = QLabel("🔒 Screen locked")
        title.setObjectName("page_title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        name = getattr(user, "full_name", None) or user.username

        who = QLabel(f"{name}, enter your password to continue.")
        who.setAlignment(Qt.AlignmentFlag.AlignCenter)
        who.setWordWrap(True)
        layout.addWidget(who)

        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setPlaceholderText("Password")
        self.password.returnPressed.connect(self.unlock)
        layout.addWidget(self.password)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        self.message.setStyleSheet("color: #b91c1c;")
        layout.addWidget(self.message)

        buttons = QHBoxLayout()

        sign_out = QPushButton("Sign out")
        sign_out.clicked.connect(self._sign_out)
        buttons.addWidget(sign_out)

        buttons.addStretch()

        unlock = QPushButton("Unlock")
        unlock.setDefault(True)
        unlock.clicked.connect(self.unlock)
        buttons.addWidget(unlock)

        layout.addLayout(buttons)

        self.password.setFocus()

    def unlock(self):

        db = SessionLocal()

        try:
            user = authenticate_user(
                db, self.user.username, self.password.text())
        except AuthenticationError as error:
            self.message.setText(str(error))
            self.password.clear()
            return
        except Exception as error:
            db.rollback()
            self.message.setText(f"Could not check the password: {error}")
            return
        finally:
            db.close()

        if user is None:
            self.message.setText("Wrong password.")
            self.password.clear()
            self.password.setFocus()
            return

        self.accept()

    def _sign_out(self):

        self.signed_out = True
        self.accept()

    def reject(self):

        # Esc must not unlock
        pass

    def closeEvent(self, event):

        if self.result() == 0 and not self.signed_out:
            event.ignore()
        else:
            super().closeEvent(event)


class AutoLock(QObject):

    def __init__(self, window, user):

        super().__init__(window)

        self.window = window
        self.user = user
        self.locked = False
        self.last_activity = time.monotonic()

        QApplication.instance().installEventFilter(self)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._check)
        self.timer.start(5000)

        QShortcut(QKeySequence("Ctrl+L"), window, activated=self.lock)

    # ---- idle

    def eventFilter(self, obj, event):

        if event.type() in ACTIVITY:
            self.last_activity = time.monotonic()

        return False

    def _check(self):

        minutes = load_minutes()

        if self.locked or minutes <= 0:
            return

        if time.monotonic() - self.last_activity >= minutes * 60:
            self.lock()

    # ---- lock / unlock

    def lock(self):

        if self.locked:
            return

        self.locked = True

        central = self.window.centralWidget()

        # hide the work, so nothing can be read behind the box
        central.setVisible(False)

        log_event("SCREEN_LOCKED", self.user)

        dialog = LockDialog(self.user, self.window)
        dialog.exec()

        central.setVisible(True)

        self.locked = False
        self.last_activity = time.monotonic()

        if dialog.signed_out:
            self.window.logout()
        else:
            log_event("SCREEN_UNLOCKED", self.user)

    def stop(self):

        self.timer.stop()

        app = QApplication.instance()

        if app is not None:
            app.removeEventFilter(self)

    # ---- the minutes

    def ask_minutes(self):

        current = load_minutes()

        minutes, ok = QInputDialog.getInt(
            self.window, "Auto-lock",
            "Lock the screen after this many idle minutes\n"
            "(0 = never lock). Ctrl+L locks at once.\n"
            "This is set for this computer only.",
            current, 0, MAX_MINUTES)

        if ok:
            save_minutes(minutes)
            QMessageBox.information(
                self.window, "Auto-lock",
                "Auto-lock is off." if minutes == 0
                else f"The screen will lock after {minutes} idle minute(s).")
