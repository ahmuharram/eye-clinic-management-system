from datetime import date

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QHeaderView,
    QCheckBox,
    QComboBox,
    QInputDialog,
    QSplitter
)

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.patient_service import (
    age_text,
    calculate_age,
    delete_patient,
    get_all_patients,
    get_delete_blockers,
    get_patient_by_code,
    search_patients
)

from backend.services import archive_service

from backend.services.patient_history_service import (
    PATIENT_TYPES,
    get_patients_overview
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.filter_bar import FilterBar
from frontend.widgets.patient_history_panel import PatientHistoryPanel
from frontend.widgets.theme import PATIENT_TYPE_COLORS

from frontend.windows.patient_details_window import (
    PatientDetailsWindow
)

from frontend.windows.legacy_import_window import LegacyImportWindow
from frontend.windows.add_patient_window import (
    AddPatientWindow
)


class PatientsPage(QWidget):

    def __init__(self):
        super().__init__()

        self.details_window = None
        self.add_patient_window = None

        # ----------------------------------
        # Main Layout
        # ----------------------------------

        layout = QVBoxLayout(self)

        layout.setContentsMargins(10, 10, 10, 10)

        layout.setSpacing(10)

        # ----------------------------------
        # Search / Actions
        # ----------------------------------

        top_row = QHBoxLayout()

        self.search_input = QLineEdit()

        self.search_input.setPlaceholderText(
            "Search by name, phone, national ID or patient code..."
        )

        self.search_input.setClearButtonEnabled(True)

        self.search_input.textChanged.connect(
            self.search_patient
        )

        top_row.addWidget(self.search_input, 1)

        # Show only one kind of patient
        self.type_combo = QComboBox()
        self.type_combo.addItem("All types")

        for kind in PATIENT_TYPES:
            self.type_combo.addItem(kind)

        self.type_combo.currentIndexChanged.connect(self.render_table)

        top_row.addWidget(self.type_combo)

        self.add_button = QPushButton("+ Add Patient")

        self.add_button.clicked.connect(
            self.add_patient
        )

        self.add_button.setVisible(
            can("patients.create")
        )

        top_row.addWidget(self.add_button)

        self.edit_button = QPushButton(
            "Edit" if can("patients.edit") else "View"
        )

        self.edit_button.clicked.connect(
            self.edit_selected_patient
        )

        top_row.addWidget(self.edit_button)

        self.delete_button = QPushButton("Delete")

        self.delete_button.clicked.connect(
            self.delete_selected_patient
        )

        self.delete_button.setVisible(
            can("patients.delete")
        )

        top_row.addWidget(self.delete_button)

        self.legacy_button = QPushButton("Import Old System")

        self.legacy_button.clicked.connect(
            self.open_legacy_import
        )

        self.legacy_button.setVisible(
            can("import.legacy")
        )

        top_row.addWidget(self.legacy_button)

        self.archive_button = QPushButton("Archive / Restore")

        self.archive_button.clicked.connect(
            self.toggle_archive
        )

        self.archive_button.setVisible(
            can("patients.archive")
        )

        top_row.addWidget(self.archive_button)

        self.archived_box = QCheckBox("Show archived")

        self.archived_box.toggled.connect(self.render_table)

        top_row.addWidget(self.archived_box)

        self.refresh_button = QPushButton("Refresh")

        self.refresh_button.clicked.connect(
            self.load_patients
        )

        top_row.addWidget(self.refresh_button)

        layout.addLayout(top_row)

        # extra filters (work together with the search box and the type)
        self.filter_bar = FilterBar()
        self.filter_bar.add_choice(
            "gender", "Gender", [("Male", "Male"), ("Female", "Female")]
        )
        self.filter_bar.add_number_range(
            "age", "Age (years)", maximum=120
        )
        self.filter_bar.changed.connect(self.render_table)
        layout.addWidget(self.filter_bar)

        # ----------------------------------
        # Patient Table
        # ----------------------------------

        self.patient_table = DataTable(
            [
                "Code",
                "Patient",
                "Phone",
                "Gender",
                "Date of Birth",
                "Age",
                "National ID",
                "Type",
                "Last Visit"
            ]
        )

        header = self.patient_table.horizontalHeader()

        header.setSectionResizeMode(
            0,
            QHeaderView.ResizeMode.ResizeToContents
        )

        header.setSectionResizeMode(
            1,
            QHeaderView.ResizeMode.Stretch
        )

        for column in (2, 3, 4, 5, 6, 7, 8):

            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents
            )

        self.patient_table.sort_by(0)

        self.patient_table.cellDoubleClicked.connect(
            self.open_patient
        )

        # The table on top, the history of the selected patient below
        self.history_panel = PatientHistoryPanel()

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self.patient_table)
        splitter.addWidget(self.history_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setChildrenCollapsible(False)

        self.patient_table.itemSelectionChanged.connect(
            self.show_history
        )

        layout.addWidget(splitter, 1)

        # ----------------------------------
        # Initial Load
        # ----------------------------------

        self.load_patients()

    # ==================================================
    # LOAD PATIENTS
    # ==================================================

    def load_patients(self):

        db = SessionLocal()

        try:

            self.populate_table(
                get_all_patients(db)
            )

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()

    # ==================================================
    # SEARCH
    # ==================================================

    def search_patient(self):

        text = self.search_input.text().strip()

        if not text:

            self.load_patients()

            return

        db = SessionLocal()

        try:

            self.populate_table(
                search_patients(db, text)
            )

        except Exception as e:

            QMessageBox.critical(
                self,
                "Search Error",
                str(e)
            )

        finally:

            db.close()

    # ==================================================
    # POPULATE TABLE
    # ==================================================

    def populate_table(self, patients):

        self._patients = list(patients)

        db = SessionLocal()

        try:

            self._overview = get_patients_overview(db)
            self._archived = archive_service.archived_ids(db)

        except Exception as e:

            self._overview = {}
            self._archived = set()

            QMessageBox.warning(self, "Load Error", str(e))

        finally:

            db.close()

        self.render_table()

    def render_table(self):

        wanted = (
            self.type_combo.currentText()
            if self.type_combo.currentIndex() > 0 else None
        )

        rows = []
        ids = []

        for patient in getattr(self, "_patients", []):

            archived = patient.id in getattr(self, "_archived", set())

            if archived and not self.archived_box.isChecked():
                continue

            info = self._overview.get(patient.id)

            kind = info["type"] if info else "New"

            if wanted and kind != wanted:
                continue

            gender = self.filter_bar.value("gender")

            if gender and (patient.gender or "") != gender:
                continue

            age = calculate_age(patient.date_of_birth)

            years = None if age is None else (
                age[0] if age[1] == "year" else 0
            )

            if not self.filter_bar.matches_number("age", years):
                continue

            dob = patient.date_of_birth

            type_item = SortableItem(kind, kind)

            colors = PATIENT_TYPE_COLORS.get(kind)

            if colors:
                type_item.setBackground(QColor(colors[0]))
                type_item.setForeground(QColor(colors[1]))

            name_text = f"{patient.first_name} {patient.last_name}".strip()

            if archived:
                type_item = SortableItem("Archived", "Archived")
                type_item.setForeground(QColor("#6b7280"))
                name_text += "  (archived)"

            last = info["last_visit"] if info else None

            rows.append(
                [
                    patient.patient_code,
                    name_text,
                    patient.phone or "",
                    patient.gender or "",
                    (
                        dob.strftime("%d/%m/%Y") if dob else "",
                        dob or date.min
                    ),
                    (
                        age_text(dob),
                        -dob.toordinal() if dob else 0
                    ),
                    patient.national_id or "",
                    type_item,
                    (
                        last.strftime("%d/%m/%Y") if last else "",
                        last.timestamp() if last else 0
                    )
                ]
            )

            ids.append(patient.id)

        self.patient_table.fill(rows, ids)

        self.history_panel.clear()

    def toggle_archive(self):

        patient_id = self.patient_table.selected_id()

        if not patient_id:

            QMessageBox.warning(
                self,
                "No Patient Selected",
                "Please select a patient first."
            )

            return

        db = SessionLocal()

        try:

            if patient_id in archive_service.archived_ids(db):

                archive_service.restore_patient(db, patient_id)

            else:

                reason, ok = QInputDialog.getText(
                    self,
                    "Archive Patient",
                    "The patient is hidden from this list, nothing is "
                    "deleted.\nWhy? (optional)"
                )

                if not ok:
                    return

                archive_service.archive_patient(db, patient_id, reason)

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Archive", str(e))

            return

        finally:

            db.close()

        self.load_patients()

    def show_history(self):

        self.history_panel.show_patient(
            self.patient_table.selected_id()
        )

    # ==================================================
    # ADD PATIENT
    # ==================================================

    def add_patient(self):

        self.add_patient_window = AddPatientWindow(
            self.load_patients
        )

        self.add_patient_window.show()

    # ==================================================
    # GET SELECTED PATIENT
    # ==================================================

    def get_selected_patient_code(self):

        code = self.patient_table.selected_text(0)

        if not code:

            QMessageBox.warning(
                self,
                "No Patient Selected",
                "Please select a patient first."
            )

            return None

        return code

    # ==================================================
    # EDIT
    # ==================================================

    def edit_selected_patient(self):

        patient_code = self.get_selected_patient_code()

        if not patient_code:

            return

        self.open_patient_by_code(patient_code)

    # ==================================================
    # OPEN PATIENT
    # ==================================================

    def open_patient(self, row, column):

        item = self.patient_table.item(row, 0)

        if not item:

            return

        self.open_patient_by_code(item.text())

    def open_patient_by_code(self, patient_code):

        db = SessionLocal()

        try:

            patient = get_patient_by_code(
                db,
                patient_code
            )

            if not patient:

                QMessageBox.warning(
                    self,
                    "Patient Not Found",
                    "The selected patient could not be found."
                )

                return

            self.details_window = PatientDetailsWindow(
                patient,
                self.load_patients
            )

            self.details_window.show()

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()

    # ==================================================
    # IMPORT
    # ==================================================

    def open_legacy_import(self):

        LegacyImportWindow(self).exec()

        self.load_patients()

    # ==================================================
    # DELETE
    # ==================================================

    def delete_selected_patient(self):

        patient_code = self.get_selected_patient_code()

        if not patient_code:

            return

        db = SessionLocal()

        try:

            patient = get_patient_by_code(db, patient_code)

            if not patient:

                QMessageBox.warning(
                    self,
                    "Patient Not Found",
                    "The selected patient could not be found."
                )

                return

            name = (
                f"{patient.first_name} {patient.last_name or ''}"
            ).strip()

            blockers = get_delete_blockers(db, patient.id)

            if blockers:

                details = "\n".join(
                    f"{count} {kind if count != 1 else kind[:-1]}"
                    for kind, count in blockers.items()
                )

                QMessageBox.warning(
                    self,
                    "Cannot Delete Patient",
                    f"This patient cannot be deleted:\n"
                    f"{name} ({patient_code})\n\n"
                    f"The patient has records:\n"
                    f"{details}\n\n"
                    f"Medical and financial records are always kept."
                )

                return

            message = (
                f"Delete this patient?\n"
                f"{name} ({patient_code})\n\n"
                f"This cannot be undone."
            )

            answer = QMessageBox.warning(
                self,
                "Delete Patient",
                message,
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

            delete_patient(db, patient.id)

            self.load_patients()

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

        finally:

            db.close()
