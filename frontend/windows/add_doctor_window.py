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

from backend.services.doctor_service import (
    create_doctor
)

from frontend.widgets.theme import light_palette


class AddDoctorWindow(QWidget):

    def __init__(
            self,
            on_saved=None
    ):

        """
        on_saved: optional function called with the new doctor's
                  code (for example "DOC-0003") after saving.
        """

        super().__init__()

        self.on_saved = on_saved

        self.setPalette(light_palette())

        self.setWindowTitle("Add Doctor")

        self.resize(640, 380)

        # ----------------------------------
        # Main Layout
        # ----------------------------------

        main_layout = QVBoxLayout(self)

        main_layout.setContentsMargins(25, 25, 25, 25)

        main_layout.setSpacing(10)

        # ----------------------------------
        # Title
        # ----------------------------------

        title = QLabel("Doctor Registration")

        title.setObjectName("page_title")

        main_layout.addWidget(title)

        note = QLabel(
            "The doctor code is generated automatically."
        )

        note.setObjectName("secondary_text")

        main_layout.addWidget(note)

        # ----------------------------------
        # Form
        # ----------------------------------

        form = QGridLayout()

        form.setHorizontalSpacing(15)

        form.setVerticalSpacing(5)

        # First / Last name

        form.addWidget(QLabel("First Name *"), 0, 0)

        self.first_name_input = QLineEdit()

        self.first_name_input.setPlaceholderText("First Name")

        form.addWidget(self.first_name_input, 1, 0)

        form.addWidget(QLabel("Last Name *"), 0, 1)

        self.last_name_input = QLineEdit()

        self.last_name_input.setPlaceholderText("Last Name")

        form.addWidget(self.last_name_input, 1, 1)

        # Specialty / Phone

        form.addWidget(QLabel("Specialty"), 2, 0)

        self.specialty_input = QLineEdit()

        self.specialty_input.setPlaceholderText(
            "For example: Orthopedics"
        )

        self.specialty_input.setMaxLength(100)

        form.addWidget(self.specialty_input, 3, 0)

        form.addWidget(QLabel("Phone"), 2, 1)

        self.phone_input = QLineEdit()

        self.phone_input.setPlaceholderText("Phone Number")

        self.phone_input.setMaxLength(20)

        form.addWidget(self.phone_input, 3, 1)

        # Email

        form.addWidget(QLabel("Email"), 4, 0, 1, 2)

        self.email_input = QLineEdit()

        self.email_input.setPlaceholderText("name@example.com")

        self.email_input.setMaxLength(200)

        form.addWidget(self.email_input, 5, 0, 1, 2)

        main_layout.addLayout(form)

        main_layout.addStretch()

        # ----------------------------------
        # Buttons
        # ----------------------------------

        buttons = QHBoxLayout()

        buttons.addStretch()

        cancel_button = QPushButton("Cancel")

        cancel_button.clicked.connect(self.close)

        buttons.addWidget(cancel_button)

        save_button = QPushButton("Save Doctor")

        save_button.clicked.connect(self.save_doctor)

        buttons.addWidget(save_button)

        main_layout.addLayout(buttons)

        # ----------------------------------
        # Keyboard Navigation
        # ----------------------------------

        self.first_name_input.returnPressed.connect(
            self.last_name_input.setFocus
        )

        self.last_name_input.returnPressed.connect(
            self.specialty_input.setFocus
        )

        self.specialty_input.returnPressed.connect(
            self.phone_input.setFocus
        )

        self.phone_input.returnPressed.connect(
            self.email_input.setFocus
        )

        self.email_input.returnPressed.connect(
            self.save_doctor
        )

        self.first_name_input.setFocus()

    # ==================================================
    # SAVE
    # ==================================================

    def save_doctor(self):

        first_name = self.first_name_input.text().strip()

        last_name = self.last_name_input.text().strip()

        if not first_name:

            QMessageBox.warning(
                self,
                "Validation Error",
                "First name is required."
            )

            self.first_name_input.setFocus()

            return

        if not last_name:

            QMessageBox.warning(
                self,
                "Validation Error",
                "Last name is required."
            )

            self.last_name_input.setFocus()

            return

        db = SessionLocal()

        try:

            doctor = create_doctor(
                db=db,
                first_name=first_name,
                last_name=last_name,
                specialty=self.specialty_input.text(),
                phone=self.phone_input.text(),
                email=self.email_input.text()
            )

            doctor_code = doctor.doctor_code

        except Exception as e:

            db.rollback()

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

            return

        finally:

            db.close()

        callback = self.on_saved

        self.close()

        if callback:

            callback(doctor_code)