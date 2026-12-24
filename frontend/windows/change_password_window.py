from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLineEdit,
    QPushButton,
    QMessageBox
)

from backend.database.db import SessionLocal
from backend.services.user_service import change_password

from frontend.widgets.theme import light_palette


class ChangePasswordWindow(QWidget):

    def __init__(self, user):
        super().__init__()

        self.user = user

        self.setPalette(light_palette())

        self.setWindowTitle("Change Password")
        self.resize(440, 340)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(10)

        title = QLabel("Change Password")
        title.setObjectName("page_title")
        layout.addWidget(title)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        self.current_input = self._password_field(form, 0, "Current password")
        self.new_input = self._password_field(form, 1, "New password")
        self.confirm_input = self._password_field(form, 2, "Repeat new password")

        self.confirm_input.returnPressed.connect(self.change_password)

        layout.addLayout(form)

        hint = QLabel(
            "At least 8 characters, with at least one letter and "
            "one number."
        )
        hint.setObjectName("secondary_text")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.close)
        buttons.addWidget(cancel)

        self.save_button = QPushButton("Change Password")
        self.save_button.clicked.connect(self.change_password)
        buttons.addWidget(self.save_button)

        layout.addLayout(buttons)

        self.current_input.setFocus()

    @staticmethod
    def _password_field(form, row, label):

        form.addWidget(QLabel(label), row, 0)

        field = QLineEdit()
        field.setEchoMode(QLineEdit.EchoMode.Password)

        form.addWidget(field, row, 1)

        return field

    def change_password(self):

        if not self.current_input.text():

            QMessageBox.warning(
                self, "Validation", "Enter your current password."
            )

            self.current_input.setFocus()

            return

        if not self.new_input.text():

            QMessageBox.warning(
                self, "Validation", "Enter a new password."
            )

            self.new_input.setFocus()

            return

        if self.new_input.text() != self.confirm_input.text():

            QMessageBox.warning(
                self, "Validation", "The new passwords do not match."
            )

            self.confirm_input.setFocus()

            return

        db = SessionLocal()

        try:

            change_password(
                db,
                self.user.id,
                self.current_input.text(),
                self.new_input.text()
            )

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, "Error", str(e))

            return

        finally:

            db.close()

        QMessageBox.information(
            self, "Success", "Password changed successfully."
        )

        self.close()