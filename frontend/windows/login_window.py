from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QVBoxLayout
)

from backend.database.db import SessionLocal
from backend.services.auth_service import (
    authenticate_user,
    AuthenticationError
)

from frontend.preferences import (
    get_language,
    restart_program,
    set_language
)
from frontend.widgets.theme import PRIMARY, app_palette
from frontend.windows.dashboard_window import DashboardWindow


class LoginWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.dashboard = None

        self.setPalette(app_palette())

        self.setWindowTitle("EyeClinic - Sign in")

        self.setFixedSize(380, 350)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(35, 30, 35, 30)
        layout.setSpacing(8)

        title = QLabel("Eye Clinic")
        title.setObjectName("page_title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        subtitle = QLabel("Sign in to continue")
        subtitle.setObjectName("secondary_text")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(subtitle)

        layout.addSpacing(12)

        layout.addWidget(QLabel("Username"))

        self.username_input = QLineEdit()
        self.username_input.setPlaceholderText("Username")
        layout.addWidget(self.username_input)

        layout.addWidget(QLabel("Password"))

        self.password_input = QLineEdit()
        self.password_input.setPlaceholderText("Password")
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.password_input)

        layout.addSpacing(8)

        self.login_button = QPushButton("Sign In")
        self.login_button.setDefault(True)
        self.login_button.clicked.connect(self.login)
        layout.addWidget(self.login_button)

        layout.addStretch()

        # Language switch: saves the choice and starts the program again
        self.language_button = QPushButton(
            "English" if get_language() == "ar" else "العربية"
        )
        self.language_button.setFlat(True)
        self.language_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.language_button.setStyleSheet(
            "QPushButton { background: transparent; border: none; "
            f"color: {PRIMARY}; font-weight: 600; padding: 4px; }}"
        )
        self.language_button.clicked.connect(self.switch_language)
        layout.addWidget(
            self.language_button,
            alignment=Qt.AlignmentFlag.AlignCenter
        )

        # Enter in the username box moves on; Enter in the password box
        # signs in.
        self.username_input.returnPressed.connect(
            self.password_input.setFocus
        )
        self.password_input.returnPressed.connect(self.login)

        self.username_input.setFocus()

    def switch_language(self):

        set_language("en" if get_language() == "ar" else "ar")

        restart_program()

    def login(self):

        username = self.username_input.text().strip()
        password = self.password_input.text()

        if not username or not password:

            QMessageBox.warning(
                self,
                "Sign In",
                "Please enter your username and password."
            )

            return

        # Stops a double click from running the (slow) check twice.
        self.login_button.setEnabled(False)

        db = SessionLocal()

        try:

            user = authenticate_user(db, username, password)

            if user:

                self.dashboard = DashboardWindow(user)

                self.dashboard.show()

                self.close()

                return

            QMessageBox.warning(
                self,
                "Login Failed",
                "Invalid username or password."
            )

        except AuthenticationError as error:

            QMessageBox.warning(self, "Login Failed", str(error))

        except Exception as error:

            QMessageBox.critical(
                self, "Error", f"Could not sign in:\n{error}"
            )

        finally:

            db.close()

            self.login_button.setEnabled(True)

        self.password_input.clear()
        self.password_input.setFocus()