from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLineEdit,
    QComboBox,
    QPushButton,
    QMessageBox
)

from backend.database.db import SessionLocal

from backend.services.user_service import create_user, VALID_ROLES

from frontend.widgets.theme import light_palette


class AddUserWindow(QWidget):

    def __init__(self, current_user, on_saved=None):

        super().__init__()

        self.current_user = current_user
        self.on_saved = on_saved

        self.setPalette(light_palette())

        self.setWindowTitle("Add User")

        self.resize(460, 330)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(10)

        title = QLabel("New User")
        title.setObjectName("page_title")
        layout.addWidget(title)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        form.addWidget(QLabel("Username *"), 0, 0)
        self.username_input = QLineEdit()
        form.addWidget(self.username_input, 0, 1)

        form.addWidget(QLabel("Role *"), 1, 0)
        self.role_combo = QComboBox()
        self.role_combo.addItems(list(VALID_ROLES))
        form.addWidget(self.role_combo, 1, 1)

        form.addWidget(QLabel("Password *"), 2, 0)
        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addWidget(self.password_input, 2, 1)

        form.addWidget(QLabel("Repeat password *"), 3, 0)
        self.repeat_input = QLineEdit()
        self.repeat_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.repeat_input.returnPressed.connect(self.save)
        form.addWidget(self.repeat_input, 3, 1)

        layout.addLayout(form)

        note = QLabel(
            "The user can change this password after signing in."
        )
        note.setObjectName("secondary_text")
        layout.addWidget(note)

        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.close)
        buttons.addWidget(cancel)

        self.save_button = QPushButton("Create User")
        self.save_button.clicked.connect(self.save)
        buttons.addWidget(self.save_button)

        layout.addLayout(buttons)

    def save(self):

        username = self.username_input.text().strip()
        password = self.password_input.text()

        if not username:

            QMessageBox.warning(
                self, "Validation", "Username is required."
            )

            self.username_input.setFocus()

            return

        if not password:

            QMessageBox.warning(
                self, "Validation", "Password is required."
            )

            self.password_input.setFocus()

            return

        if password != self.repeat_input.text():

            QMessageBox.warning(
                self, "Validation", "The two passwords do not match."
            )

            self.repeat_input.setFocus()

            return

        db = SessionLocal()

        try:

            create_user(
                db=db,
                current_user=self.current_user,
                username=username,
                password=password,
                role=self.role_combo.currentText()
            )

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        if self.on_saved:
            self.on_saved()

        QMessageBox.information(
            self, "Success", "User created successfully."
        )

        self.close()