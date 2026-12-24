from datetime import datetime, timezone

from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QComboBox,
    QGroupBox
)

from backend.database.db import SessionLocal

from backend.services.user_service import (
    update_user,
    reset_password,
    delete_user,
    VALID_ROLES
)

from frontend.widgets.theme import light_palette


class UserDetailsWindow(QWidget):

    def __init__(self, current_user, user, on_changed=None):

        """on_changed: optional function called after the account changes."""

        super().__init__()

        self.current_user = current_user
        self.user = user
        self.on_changed = on_changed

        self.is_self = current_user is not None and (
            current_user.id == user.id
        )

        self.setPalette(light_palette())

        self.setWindowTitle(f"User - {user.username}")

        self.resize(500, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(10)

        title = QLabel(user.username)
        title.setObjectName("page_title")
        layout.addWidget(title)

        self.info_label = QLabel()
        self.info_label.setObjectName("secondary_text")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        # ----------------------------------
        # Account
        # ----------------------------------

        account = QGroupBox("Account")

        form = QGridLayout(account)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        form.addWidget(QLabel("Username"), 0, 0)
        self.username_input = QLineEdit(user.username)
        form.addWidget(self.username_input, 0, 1)

        form.addWidget(QLabel("Role"), 1, 0)
        self.role_combo = QComboBox()
        self.role_combo.addItems(list(VALID_ROLES))

        index = self.role_combo.findText(user.role)

        if index >= 0:
            self.role_combo.setCurrentIndex(index)

        form.addWidget(self.role_combo, 1, 1)

        form.addWidget(QLabel("Status"), 2, 0)
        self.status_combo = QComboBox()
        self.status_combo.addItems(["Active", "Inactive"])
        self.status_combo.setCurrentText(
            "Active" if user.active else "Inactive"
        )
        form.addWidget(self.status_combo, 2, 1)

        # Changing your own role or status could lock you out.
        if self.is_self:
            self.role_combo.setEnabled(False)
            self.status_combo.setEnabled(False)

        account_buttons = QHBoxLayout()
        account_buttons.addStretch()

        self.unlock_button = QPushButton("Unlock Account")
        self.unlock_button.clicked.connect(self.unlock)
        account_buttons.addWidget(self.unlock_button)

        self.save_button = QPushButton("Save Changes")
        self.save_button.clicked.connect(self.save_changes)
        account_buttons.addWidget(self.save_button)

        form.addLayout(account_buttons, 3, 0, 1, 2)

        layout.addWidget(account)

        # ----------------------------------
        # Password
        # ----------------------------------

        password_box = QGroupBox("Reset password")

        password_form = QGridLayout(password_box)
        password_form.setHorizontalSpacing(12)
        password_form.setVerticalSpacing(8)

        password_form.addWidget(QLabel("New password"), 0, 0)
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        password_form.addWidget(self.password_input, 0, 1)

        password_form.addWidget(QLabel("Repeat password"), 1, 0)
        self.repeat_input = QLineEdit()
        self.repeat_input.setEchoMode(QLineEdit.EchoMode.Password)
        password_form.addWidget(self.repeat_input, 1, 1)

        self.password_button = QPushButton("Reset Password")
        self.password_button.clicked.connect(self.change_password)

        password_row = QHBoxLayout()
        password_row.addStretch()
        password_row.addWidget(self.password_button)

        password_form.addLayout(password_row, 2, 0, 1, 2)

        layout.addWidget(password_box)

        layout.addStretch()

        # ----------------------------------
        # Footer
        # ----------------------------------

        footer = QHBoxLayout()

        self.delete_button = QPushButton("Delete User")
        self.delete_button.setToolTip(
            "Permanently removes the account. Deactivating is usually "
            "better because it keeps the history."
        )
        self.delete_button.clicked.connect(self.remove_user)
        self.delete_button.setEnabled(not self.is_self)
        footer.addWidget(self.delete_button)

        footer.addStretch()

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        footer.addWidget(close_button)

        layout.addLayout(footer)

        self.refresh_info()

    # ==================================================

    def _is_locked(self):

        locked_until = getattr(self.user, "locked_until", None)

        if locked_until is None:
            return False

        if locked_until.tzinfo is None:
            locked_until = locked_until.replace(tzinfo=timezone.utc)

        return locked_until > datetime.now(timezone.utc)

    def refresh_info(self):

        created = getattr(self.user, "created_at", None)

        lines = [
            f"Created: {created:%d/%m/%Y}" if created else "",
            "You are editing your own account: role and status are "
            "locked." if self.is_self else ""
        ]

        if self._is_locked():
            lines.append(
                "This account is locked after too many failed sign-ins."
            )

        self.info_label.setText("\n".join(x for x in lines if x))

        self.unlock_button.setVisible(self._is_locked())

    def _changed(self):

        if self.on_changed:
            self.on_changed()

    def _save_account(self):

        update_user(
            db=self._db,
            current_user=self.current_user,
            user_id=self.user.id,
            username=self.username_input.text(),
            role=self.role_combo.currentText(),
            active=self.status_combo.currentText() == "Active"
        )

    def _run(self, action, success_message):

        """Run one service call with its own session and report the result."""

        self._db = SessionLocal()

        try:

            action()

        except Exception as e:

            self._db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return False

        finally:

            self._db.close()

        QMessageBox.information(self, "Success", success_message)

        self._changed()

        return True

    # ==================================================
    # ACTIONS
    # ==================================================

    def save_changes(self):

        if self._run(self._save_account, "User updated successfully."):

            self.setWindowTitle(
                f"User - {self.username_input.text().strip()}"
            )

    def unlock(self):

        # Saving an active account also clears the lock-out.
        if self._run(self._save_account, "Account unlocked."):

            self.user.locked_until = None

            self.refresh_info()

    def change_password(self):

        password = self.password_input.text()

        if not password:

            QMessageBox.warning(
                self, "Validation", "Enter a new password."
            )

            return

        if password != self.repeat_input.text():

            QMessageBox.warning(
                self, "Validation", "The two passwords do not match."
            )

            return

        def action():

            reset_password(
                db=self._db,
                current_user=self.current_user,
                user_id=self.user.id,
                new_password=password
            )

        if self._run(action, "Password updated."):

            self.password_input.clear()
            self.repeat_input.clear()

            self.user.locked_until = None

            self.refresh_info()

    def remove_user(self):

        reply = QMessageBox.question(
            self,
            "Delete User",
            f"Permanently delete '{self.user.username}'?\n\n"
            "This cannot be undone. To stop someone signing in but keep "
            "the history, set the status to Inactive instead."
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        def action():

            delete_user(
                db=self._db,
                current_user=self.current_user,
                user_id=self.user.id
            )

        if self._run(action, "User deleted."):

            self.close()