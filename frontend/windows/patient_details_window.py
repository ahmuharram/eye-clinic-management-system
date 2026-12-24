from PyQt6.QtCore import QDate, Qt

from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QTextEdit,
    QPushButton,
    QMessageBox,
    QTableWidget,
    QTableWidgetItem,
    QComboBox,
    QDateEdit,
    QHeaderView,
    QScrollArea,
    QGroupBox,
    QFormLayout,
    QAbstractItemView
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.patient_service import (
    DuplicateNationalIdError,
    get_patient_by_code,
    national_id_mismatches,
    update_patient
)

from frontend.widgets.national_id_assistant import NationalIdAssistant

from backend.services.visit_service import (
    get_patient_visits
)

from frontend.widgets.patient_history_panel import PatientHistoryPanel

from frontend.widgets.patient_fields import (
    DateOfBirthEdit,
    MedicalFieldsBox
)

from frontend.windows.visit_details_window import VisitDetailsWindow
from backend.services.file_service import count_files
from frontend.windows.label_dialog import LabelDialog
from frontend.windows.patient_files_window import PatientFilesWindow
from frontend.windows.add_visit_window import (
    AddVisitWindow
)


class PatientDetailsWindow(QWidget):

    def __init__(self, patient, refresh_callback=None):

        super().__init__()

        # What the logged-in user may do in this window
        self.can_edit = can("patients.edit")
        self.can_view_visits = can("visits.view")
        self.can_add_visits = can("visits.create")

        self.patient = patient
        self.refresh_callback = refresh_callback
        self.add_visit_window = None

        self.files_window = None

        self.setWindowTitle(
            f"Patient - {patient.first_name} {patient.last_name}"
        )

        self.resize(1000, 750)

        # ==========================================================
        # MAIN LAYOUT
        # ==========================================================

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(15, 15, 15, 15)

        # ==========================================================
        # SCROLL AREA
        # ==========================================================

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        outer_layout.addWidget(scroll)

        content = QWidget()
        scroll.setWidget(content)

        main_layout = QVBoxLayout(content)
        main_layout.setContentsMargins(5, 5, 5, 5)
        main_layout.setSpacing(12)

        # ==========================================================
        # TITLE
        # ==========================================================

        title = QLabel(
            f"{patient.first_name} {patient.last_name}"
        )

        title.setObjectName("page_title")

        main_layout.addWidget(title)

        subtitle = QLabel(
            f"Patient Code: {patient.patient_code}"
        )

        subtitle.setObjectName("secondary_text")

        main_layout.addWidget(subtitle)

        # ==========================================================
        # PATIENT INFORMATION
        # ==========================================================

        information_group = QGroupBox(
            "Patient Information"
        )

        information_layout = QVBoxLayout(
            information_group
        )

        information_layout.setSpacing(10)

        # ----------------------------------------------------------
        # Patient Code
        # ----------------------------------------------------------

        code_row = QHBoxLayout()

        code_label = QLabel("Patient Code")

        self.code_input = QLineEdit(
            patient.patient_code
        )

        self.code_input.setReadOnly(True)

        code_row.addWidget(code_label)
        code_row.addWidget(self.code_input)

        information_layout.addLayout(code_row)

        # ----------------------------------------------------------
        # First Name + Last Name
        # ----------------------------------------------------------

        name_row = QHBoxLayout()
        name_row.setSpacing(12)

        first_name_layout = QVBoxLayout()

        first_name_label = QLabel(
            "First Name *"
        )

        self.first_name_input = QLineEdit(
            patient.first_name
        )

        self.first_name_input.setPlaceholderText(
            "First Name"
        )

        first_name_layout.addWidget(
            first_name_label
        )

        first_name_layout.addWidget(
            self.first_name_input
        )

        last_name_layout = QVBoxLayout()

        last_name_label = QLabel(
            "Last Name"
        )

        self.last_name_input = QLineEdit(
            patient.last_name
        )

        self.last_name_input.setPlaceholderText(
            "Last Name"
        )

        last_name_layout.addWidget(
            last_name_label
        )

        last_name_layout.addWidget(
            self.last_name_input
        )

        name_row.addLayout(
            first_name_layout
        )

        name_row.addLayout(
            last_name_layout
        )

        information_layout.addLayout(
            name_row
        )

        # ----------------------------------------------------------
        # Phone + National ID
        # ----------------------------------------------------------

        contact_row = QHBoxLayout()
        contact_row.setSpacing(12)

        phone_layout = QVBoxLayout()

        phone_label = QLabel(
            "Phone *"
        )

        self.phone_input = QLineEdit(
            patient.phone
        )

        self.phone_input.setPlaceholderText(
            "Phone Number"
        )

        self.phone_input.setMaxLength(15)

        phone_layout.addWidget(
            phone_label
        )

        phone_layout.addWidget(
            self.phone_input
        )

        national_id_layout = QVBoxLayout()

        national_id_label = QLabel(
            "National ID *"
        )

        self.national_id_input = QLineEdit(
            patient.national_id or ""
        )

        self.national_id_input.setPlaceholderText(
            "National ID"
        )

        self.national_id_input.setMaxLength(15)

        national_id_layout.addWidget(
            national_id_label
        )

        national_id_layout.addWidget(
            self.national_id_input
        )

        contact_row.addLayout(
            phone_layout
        )

        contact_row.addLayout(
            national_id_layout
        )

        information_layout.addLayout(
            contact_row
        )

        # ----------------------------------------------------------
        # Gender + Date of Birth
        # ----------------------------------------------------------

        personal_row = QHBoxLayout()
        personal_row.setSpacing(12)

        gender_layout = QVBoxLayout()

        gender_label = QLabel(
            "Gender"
        )

        self.gender_combo = QComboBox()

        self.gender_combo.addItems(
            [
                "",
                "Male",
                "Female"
            ]
        )

        if patient.gender:

            index = self.gender_combo.findText(
                patient.gender
            )

            if index >= 0:
                self.gender_combo.setCurrentIndex(
                    index
                )

        gender_layout.addWidget(
            gender_label
        )

        gender_layout.addWidget(
            self.gender_combo
        )

        dob_layout = QVBoxLayout()

        dob_label = QLabel(
            "Date of Birth"
        )

        self.dob_input = DateOfBirthEdit()

        self.dob_input.set_value(
            patient.date_of_birth
        )

        dob_layout.addWidget(
            dob_label
        )

        dob_layout.addWidget(
            self.dob_input
        )

        # Fills date of birth / gender from a 14-digit ID (only when
        # they are empty) and warns about a duplicate ID.
        self.existing_window = None

        self.id_assistant = NationalIdAssistant(
            self.national_id_input,
            self.dob_input,
            self.gender_combo,
            exclude_id=patient.id,
            open_patient=self.open_existing_patient
        )

        national_id_layout.addWidget(self.id_assistant.panel)

        personal_row.addLayout(
            gender_layout
        )

        personal_row.addLayout(
            dob_layout
        )

        information_layout.addLayout(
            personal_row
        )

        # ----------------------------------------------------------
        # Address
        # ----------------------------------------------------------

        address_label = QLabel(
            "Address"
        )

        self.address_input = QTextEdit()

        self.address_input.setPlaceholderText(
            "Patient address"
        )

        self.address_input.setPlainText(
            patient.address or ""
        )

        self.address_input.setFixedHeight(
            70
        )

        information_layout.addWidget(
            address_label
        )

        information_layout.addWidget(
            self.address_input
        )

        # ----------------------------------------------------------
        # Notes
        # ----------------------------------------------------------

        notes_label = QLabel(
            "Notes"
        )

        self.notes_input = QTextEdit()

        self.notes_input.setPlaceholderText(
            "Additional patient notes"
        )

        self.notes_input.setPlainText(
            patient.notes or ""
        )

        self.notes_input.setFixedHeight(
            90
        )

        information_layout.addWidget(
            notes_label
        )

        information_layout.addWidget(
            self.notes_input
        )

        self.medical_box = MedicalFieldsBox()

        self.medical_box.load(patient)

        information_layout.addWidget(
            self.medical_box
        )

        if not self.can_edit:

            self.medical_box.set_read_only(True)

            for field in (
                self.first_name_input,
                self.last_name_input,
                self.phone_input,
                self.national_id_input,
                self.address_input,
                self.notes_input
            ):

                field.setReadOnly(True)

            self.gender_combo.setEnabled(False)
            self.dob_input.set_read_only(True)

        main_layout.addWidget(
            information_group
        )

        # ==========================================================
        # BUTTONS
        # ==========================================================

        button_layout = QHBoxLayout()
        button_layout.setSpacing(10)

        self.save_button = QPushButton(
            "Save Changes"
        )

        self.add_visit_button = QPushButton(
            "Add Visit"
        )

        self.save_button.clicked.connect(
            self.save_changes
        )

        self.add_visit_button.clicked.connect(
            self.add_visit
        )

        self.view_visit_button = QPushButton(
            "View / Print Visit"
        )

        self.view_visit_button.clicked.connect(
            self.open_selected_visit
        )

        self.view_visit_button.setVisible(self.can_view_visits)

        self.save_button.setVisible(self.can_edit)

        self.add_visit_button.setVisible(self.can_add_visits)

        button_layout.addWidget(
            self.save_button
        )

        self.files_button = QPushButton("Files")
        self.files_button.clicked.connect(self.open_files)
        self.files_button.setVisible(can("files.view"))
        button_layout.addWidget(self.files_button)

        self.label_button = QPushButton("Print Label")
        self.label_button.clicked.connect(self.print_label)
        self.label_button.setVisible(can("labels.print"))
        button_layout.addWidget(self.label_button)

        button_layout.addWidget(
            self.add_visit_button
        )

        button_layout.addWidget(
            self.view_visit_button
        )

        # Outside the scroll area, so the buttons are always visible
        outer_layout.addLayout(
            button_layout
        )

        # ==========================================================
        # VISIT HISTORY
        # ==========================================================

        visits_group = QGroupBox(
            "Visit History"
        )

        visits_layout = QVBoxLayout(
            visits_group
        )

        self.visits_table = QTableWidget()

        self.visits_table.setColumnCount(
            4
        )

        self.visits_table.setHorizontalHeaderLabels(
            [
                "Date",
                "Complaint",
                "Diagnosis",
                "Treatment"
            ]
        )

        # Read-only
        self.visits_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        # Select complete rows
        self.visits_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.visits_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        # Alternating rows
        self.visits_table.setAlternatingRowColors(
            True
        )

        # Header
        header = self.visits_table.horizontalHeader()

        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.ResizeToContents
        )

        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch
        )

        header.setSectionResizeMode(
            2,
            QHeaderView.ResizeMode.Stretch
        )

        header.setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.Stretch
        )

        # Let table show enough rows but not take over
        self.visits_table.setMinimumHeight(
            180
        )

        self.visits_table.setMaximumHeight(
            350
        )

        self.visits_table.cellDoubleClicked.connect(
            lambda row, column: self.open_selected_visit()
        )

        visits_layout.addWidget(
            self.visits_table
        )

        visits_group.setVisible(self.can_view_visits)

        main_layout.addWidget(
            visits_group
        )

        # Everything the patient did at the clinic, newest first
        self.history_panel = PatientHistoryPanel()

        self.history_panel.table.setMinimumHeight(200)

        main_layout.addWidget(
            self.history_panel
        )

        self.history_panel.show_patient(patient.id)

        # ==========================================================
        # LOAD VISITS
        # ==========================================================

        if self.can_view_visits:

            self.load_visits()

        self.update_files_button()

    # ==============================================================
    # SAVE CHANGES
    # ==============================================================

    def save_changes(self):

        db = SessionLocal()

        try:

            patient = get_patient_by_code(
                db,
                self.patient.patient_code
            )

            if not patient:

                raise Exception(
                    "Patient not found."
                )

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

            phone = (
                self.phone_input
                .text()
                .strip()
            )

            if not first_name:

                raise Exception(
                    "First name is required."
                )

            if not phone:

                raise Exception(
                    "Phone number is required."
                )

            problems = national_id_mismatches(
                self.national_id_input.text(),
                self.dob_input.value(),
                self.gender_combo.currentText()
            )

            if problems:

                answer = QMessageBox.question(
                    self,
                    "Check the National ID",
                    "The national ID says: " + ", ".join(problems)
                    + ".\n\nThis is different from what is entered. "
                    "Save anyway?",
                    QMessageBox.StandardButton.Yes
                    | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )

                if answer != QMessageBox.StandardButton.Yes:
                    return

            updated_patient = update_patient(
                db=db,
                patient=patient,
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

            self.patient = updated_patient
            if self.refresh_callback:
                self.refresh_callback()

            self.setWindowTitle(
                f"Patient - "
                f"{updated_patient.first_name} "
                f"{updated_patient.last_name}"
            )

            QMessageBox.information(
                self,
                "Success",
                "Patient updated successfully."
            )

        except DuplicateNationalIdError as duplicate:

            db.rollback()

            answer = QMessageBox.question(
                self,
                "Patient Already Exists",
                f"Another patient already has this national ID:\n\n"
                f"{duplicate.patient_name} ({duplicate.patient_code})\n\n"
                f"Open that patient's file?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes
            )

            if answer == QMessageBox.StandardButton.Yes:
                self.open_existing_patient(duplicate.patient_code)

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()

    def open_existing_patient(self, patient_code):

        db = SessionLocal()

        try:

            other = get_patient_by_code(db, patient_code)

            if not other:
                return

            self.existing_window = PatientDetailsWindow(
                other,
                self.refresh_callback
            )

            self.existing_window.show()

        finally:

            db.close()

    # ==============================================================
    # LOAD VISITS
    # ==============================================================

    def load_visits(self):

        db = SessionLocal()

        try:

            visits = get_patient_visits(
                db,
                self.patient.id
            )

            self.visits_table.setRowCount(
                len(visits)
            )

            for row, visit in enumerate(
                visits
            ):

                date_item = QTableWidgetItem(
                    visit.visit_date.strftime(
                        "%d/%m/%Y"
                    )
                )

                date_item.setData(
                    Qt.ItemDataRole.UserRole,
                    visit.id
                )

                self.visits_table.setItem(
                    row,
                    0,
                    date_item
                )

                self.visits_table.setItem(
                    row,
                    1,
                    QTableWidgetItem(
                        visit.complaint or ""
                    )
                )

                self.visits_table.setItem(
                    row,
                    2,
                    QTableWidgetItem(
                        visit.diagnosis or ""
                    )
                )

                self.visits_table.setItem(
                    row,
                    3,
                    QTableWidgetItem(
                        visit.treatment or ""
                    )
                )

        finally:

            db.close()

    # ==============================================================
    # ADD VISIT
    # ==============================================================

    def update_files_button(self):

        if not can("files.view"):
            return

        db = SessionLocal()

        try:
            number = count_files(db, self.patient.id)
        except Exception:
            db.rollback()
            number = 0
        finally:
            db.close()

        self.files_button.setText(f"Files ({number})" if number else "Files")

    def open_files(self):

        self.files_window = PatientFilesWindow(
            self.patient, on_changed=self.update_files_button
        )
        self.files_window.show()

    def print_label(self):

        LabelDialog(self, self.patient).exec()

    def open_selected_visit(self):

        row = self.visits_table.currentRow()

        item = self.visits_table.item(row, 0) if row >= 0 else None

        if item is None:

            QMessageBox.information(
                self,
                "Visit",
                "Select a visit from the list first."
            )

            return

        self.visit_window = VisitDetailsWindow(
            item.data(Qt.ItemDataRole.UserRole)
        )

        self.visit_window.show()

    def add_visit(self):

        self.add_visit_window = AddVisitWindow(
            self.patient,
            self.refresh_after_visit
        )

        self.add_visit_window.show()

    # ==============================================================
    # REFRESH AFTER VISIT
    # ==============================================================

    def refresh_after_visit(self):

        self.load_visits()

        self.history_panel.show_patient(self.patient.id)