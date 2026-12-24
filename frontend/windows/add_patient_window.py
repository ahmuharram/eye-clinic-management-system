from PyQt6.QtCore import QDate, Qt

from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QGridLayout,
    QLineEdit,
    QTextEdit,
    QPushButton,
    QMessageBox,
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QApplication,
    QScrollArea
)

from backend.database.db import SessionLocal

from backend.services.patient_service import (
    DuplicateNationalIdError,
    create_patient,
    get_patient_by_code,
    national_id_mismatches
)

from frontend.widgets.national_id_assistant import NationalIdAssistant
from frontend.windows.patient_details_window import PatientDetailsWindow

from frontend.widgets.patient_fields import (
    DateOfBirthEdit,
    MedicalFieldsBox
)


class AddPatientWindow(QWidget):

    def __init__(
            self,
            refresh_callback,
            created_callback=None
    ):

        super().__init__()

        self.refresh_callback = (
            refresh_callback
        )

        # called with the new patient's id after a successful save
        # (the waiting room uses it to check a walk-in patient in)
        self.created_callback = created_callback

        self.setWindowTitle(
            "Add Patient"
        )

        # Never taller than the screen: the form scrolls and the
        # Save button stays visible at the bottom.
        screen = QApplication.primaryScreen().availableGeometry()

        self.resize(
            720,
            min(780, int(screen.height() * 0.88))
        )

        # ----------------------------------
        # Main Layout
        # ----------------------------------

        main_layout = QVBoxLayout(
            self
        )

        main_layout.setContentsMargins(
            25,
            25,
            25,
            25
        )

        main_layout.setSpacing(
            10
        )

        # ----------------------------------
        # Title
        # ----------------------------------

        title = QLabel(
            "Patient Registration"
        )

        title.setObjectName(
            "page_title"
        )

        main_layout.addWidget(
            title
        )

        # ----------------------------------
        # Form
        # ----------------------------------

        form = QGridLayout()

        form.setHorizontalSpacing(
            15
        )

        form.setVerticalSpacing(
            5
        )

        # ----------------------------------
        # First Name
        # ----------------------------------

        form.addWidget(
            QLabel("First Name *"),
            0,
            0
        )

        self.first_name_input = QLineEdit()

        self.first_name_input.setPlaceholderText(
            "First Name"
        )

        form.addWidget(
            self.first_name_input,
            1,
            0
        )

        # ----------------------------------
        # Last Name
        # ----------------------------------

        form.addWidget(
            QLabel("Last Name"),
            0,
            1
        )

        self.last_name_input = QLineEdit()

        self.last_name_input.setPlaceholderText(
            "Last Name"
        )

        form.addWidget(
            self.last_name_input,
            1,
            1
        )

        # ----------------------------------
        # Phone
        # ----------------------------------

        form.addWidget(
            QLabel("Phone *"),
            2,
            0
        )

        self.phone_input = QLineEdit()

        self.phone_input.setPlaceholderText(
            "Phone Number"
        )

        self.phone_input.setMaxLength(
            15
        )

        form.addWidget(
            self.phone_input,
            3,
            0,
            Qt.AlignmentFlag.AlignTop
        )

        form.setColumnStretch(0, 1)
        form.setColumnStretch(1, 1)

        # ----------------------------------
        # National ID
        # ----------------------------------

        form.addWidget(
            QLabel("National ID *"),
            2,
            1
        )

        self.national_id_input = QLineEdit()

        self.national_id_input.setPlaceholderText(
            "7-15 letters or numbers"
        )

        self.national_id_input.setMaxLength(
            15
        )

        # The input and (below it) the national-ID helper notices
        self.id_cell = QVBoxLayout()
        self.id_cell.setSpacing(4)
        self.id_cell.addWidget(self.national_id_input)

        form.addLayout(
            self.id_cell,
            3,
            1
        )

        # ----------------------------------
        # Gender
        # ----------------------------------

        form.addWidget(
            QLabel("Gender"),
            4,
            0
        )

        self.gender_combo = QComboBox()

        self.gender_combo.addItems(
            [
                "",
                "Male",
                "Female"
            ]
        )

        form.addWidget(
            self.gender_combo,
            5,
            0
        )

        # ----------------------------------
        # Date of Birth
        # ----------------------------------

        form.addWidget(
            QLabel("Date of Birth"),
            4,
            1
        )

        self.dob_input = DateOfBirthEdit()

        form.addWidget(
            self.dob_input,
            5,
            1
        )

        # Fills date of birth / gender from a 14-digit ID and warns when
        # the ID already belongs to another patient.
        self.existing_window = None

        self.id_assistant = NationalIdAssistant(
            self.national_id_input,
            self.dob_input,
            self.gender_combo,
            open_patient=self.open_existing_patient
        )

        self.id_cell.addWidget(self.id_assistant.panel)

        # ----------------------------------
        # Address
        # ----------------------------------

        form.addWidget(
            QLabel("Address"),
            6,
            0,
            1,
            2
        )

        self.address_input = QTextEdit()

        self.address_input.setPlaceholderText(
            "Address"
        )

        self.address_input.setFixedHeight(
            65
        )

        form.addWidget(
            self.address_input,
            7,
            0,
            1,
            2
        )

        # ----------------------------------
        # Notes
        # ----------------------------------

        form.addWidget(
            QLabel("Notes"),
            8,
            0,
            1,
            2
        )

        self.notes_input = QTextEdit()

        self.notes_input.setPlaceholderText(
            "Notes"
        )

        self.notes_input.setFixedHeight(
            75
        )

        form.addWidget(
            self.notes_input,
            9,
            0,
            1,
            2
        )

        self.medical_box = MedicalFieldsBox()

        form.addWidget(
            self.medical_box,
            10,
            0,
            1,
            2
        )

        content = QWidget()

        content.setLayout(form)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(content)

        main_layout.addWidget(
            scroll,
            1
        )

        # ----------------------------------
        # Buttons
        # ----------------------------------

        buttons = QHBoxLayout()

        buttons.addStretch()

        cancel_button = QPushButton(
            "Cancel"
        )

        cancel_button.clicked.connect(
            self.close
        )

        buttons.addWidget(
            cancel_button
        )

        save_button = QPushButton(
            "Save Patient"
        )

        save_button.clicked.connect(
            self.save_patient
        )

        buttons.addWidget(
            save_button
        )

        main_layout.addLayout(
            buttons
        )

        # ----------------------------------
        # Keyboard Navigation
        # ----------------------------------

        self.first_name_input.returnPressed.connect(
            self.last_name_input.setFocus
        )

        self.last_name_input.returnPressed.connect(
            self.phone_input.setFocus
        )

        self.phone_input.returnPressed.connect(
            self.national_id_input.setFocus
        )

    # ==================================================
    # SAVE
    # ==================================================

    def save_patient(self):

        first_name = (
            self.first_name_input
            .text()
            .strip()
        )

        last_name = (
            self.last_name_input
            .text()
            .strip()
        )

        # Only the first name and the phone are required.

        phone = (
            self.phone_input
            .text()
            .strip()
        )

        # ----------------------------------
        # Basic Validation
        # ----------------------------------

        if not first_name:

            QMessageBox.warning(
                self,
                "Validation Error",
                "First name is required."
            )

            self.first_name_input.setFocus()

            return

        if not phone:

            QMessageBox.warning(
                self,
                "Validation Error",
                "Phone number is required."
            )

            self.phone_input.setFocus()

            return

        if not self.national_id_input.text().strip():

            QMessageBox.warning(
                self,
                "Validation Error",
                "National ID is required."
            )

            self.national_id_input.setFocus()

            return

        # ----------------------------------
        # Does the ID agree with the date of birth / gender entered?
        # ----------------------------------

        problems = national_id_mismatches(
            self.national_id_input.text(),
            self.dob_input.value(),
            self.gender_combo.currentText()
        )

        if problems:

            answer = QMessageBox.question(
                self,
                "Check the National ID",
                "The national ID says: " + ", ".join(problems) + ".\n\n"
                "This is different from what you entered. Save anyway?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

        # ----------------------------------
        # Database
        # ----------------------------------

        db = SessionLocal()

        try:

            new_patient = create_patient(
                db=db,
                first_name=first_name,
                last_name=last_name,
                phone=phone,
                national_id=(
                    self.national_id_input
                    .text()
                    .strip()
                ),
                gender=(
                    self.gender_combo
                    .currentText()
                ),
                date_of_birth=self.dob_input.value(),
                address=(
                    self.address_input
                    .toPlainText()
                    .strip()
                ),
                notes=(
                    self.notes_input
                    .toPlainText()
                    .strip()
                ),
                medical=self.medical_box.values()
            )

            QMessageBox.information(
                self,
                "Success",
                "Patient registered successfully."
            )

            # Refresh PatientsPage

            new_patient_id = new_patient.id

            if self.refresh_callback:

                self.refresh_callback()

            self.close()

            if self.created_callback:

                self.created_callback(new_patient_id)

        except DuplicateNationalIdError as duplicate:

            db.rollback()

            answer = QMessageBox.question(
                self,
                "Patient Already Exists",
                f"A patient with this national ID is already registered:\n\n"
                f"{duplicate.patient_name} ({duplicate.patient_code})\n\n"
                f"Open that patient's file?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )

            if answer == QMessageBox.StandardButton.Yes:
                self.open_existing_patient(duplicate.patient_code)

        except Exception as e:

            db.rollback()

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()

    # ==================================================
    # OPEN AN EXISTING PATIENT
    # ==================================================

    def open_existing_patient(self, patient_code):

        db = SessionLocal()

        try:

            patient = get_patient_by_code(db, patient_code)

            if not patient:
                return

            self.existing_window = PatientDetailsWindow(
                patient,
                self.refresh_callback
            )

            self.existing_window.show()

        finally:

            db.close()