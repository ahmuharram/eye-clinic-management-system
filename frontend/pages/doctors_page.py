from datetime import datetime

from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QHeaderView,
    QTableWidgetItem
)
from PyQt6.QtGui import QColor

from backend.database.db import SessionLocal
from frontend.widgets.filter_bar import FilterBar

from backend.security.authorization import can

from backend.services.doctor_service import (
    get_all_doctors,
    get_doctor_by_code,
    search_doctors,
    update_doctor
)

from backend.services.appointment_service import (
    get_doctor_appointments
)

from frontend.widgets.data_table import DataTable

from frontend.widgets.theme import STATUS_COLORS

from frontend.windows.doctor_details_window import (
    DoctorDetailsWindow
)

from frontend.windows.add_doctor_window import (
    AddDoctorWindow
)


SCHEDULE_TAB = 1


class DoctorsPage(QWidget):

    def __init__(self):

        super().__init__()

        self.details_window = None
        self.add_doctor_window = None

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
            "Search by code, name, specialty, phone or email..."
        )

        self.search_input.setClearButtonEnabled(True)

        self.search_input.textChanged.connect(
            self.search_doctor
        )

        top_row.addWidget(self.search_input, 1)

        self.add_button = QPushButton("+ Add Doctor")

        self.add_button.clicked.connect(
            self.add_doctor
        )

        self.add_button.setVisible(
            can("doctors.create")
        )

        top_row.addWidget(self.add_button)

        self.edit_button = QPushButton(
            "Edit / Schedule"
            if can("doctors.edit", "schedules.edit")
            else "View"
        )

        self.edit_button.clicked.connect(
            self.edit_selected_doctor
        )

        top_row.addWidget(self.edit_button)

        self.status_button = QPushButton("Deactivate")

        self.status_button.clicked.connect(
            self.toggle_selected_active
        )

        self.status_button.setVisible(
            can("doctors.deactivate")
        )

        top_row.addWidget(self.status_button)

        self.refresh_button = QPushButton("Refresh")

        self.refresh_button.clicked.connect(
            self.load_doctors
        )

        top_row.addWidget(self.refresh_button)

        layout.addLayout(top_row)

        self.filter_bar = FilterBar()
        self.filter_bar.add_choice("specialty", "Specialty", [])
        self.filter_bar.add_choice(
            "status", "Status", [("Active", True), ("Inactive", False)]
        )
        self.filter_bar.changed.connect(self.search_doctor)
        layout.addWidget(self.filter_bar)

        # ----------------------------------
        # Doctors Table
        # ----------------------------------

        self.doctors_table = DataTable(
            [
                "Code",
                "Name",
                "Specialty",
                "Phone",
                "Email",
                "Status"
            ]
        )

        header = self.doctors_table.horizontalHeader()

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
            QHeaderView.ResizeMode.ResizeToContents
        )

        header.setSectionResizeMode(
            3,
            QHeaderView.ResizeMode.ResizeToContents
        )

        header.setSectionResizeMode(
            4,
            QHeaderView.ResizeMode.Stretch
        )

        header.setSectionResizeMode(
            5,
            QHeaderView.ResizeMode.ResizeToContents
        )

        self.doctors_table.sort_by(0)

        self.doctors_table.cellDoubleClicked.connect(
            self.open_doctor
        )

        self.doctors_table.itemSelectionChanged.connect(
            self.update_status_button
        )

        layout.addWidget(self.doctors_table, 1)

        self.load_doctors()

    # ==================================================
    # LOAD / SEARCH
    # ==================================================

    def load_doctors(self):

        db = SessionLocal()

        try:

            doctors = get_all_doctors(db)

            self.filter_bar.set_choices(
                "specialty",
                [(name, name) for name in sorted(
                    {d.specialty for d in doctors if d.specialty})]
            )

            self.populate_table(doctors)

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()

    def search_doctor(self):

        text = self.search_input.text().strip()

        if not text:

            self.load_doctors()

            return

        db = SessionLocal()

        try:

            self.populate_table(
                search_doctors(db, text)
            )

        except Exception as e:

            QMessageBox.critical(
                self,
                "Search Error",
                str(e)
            )

        finally:

            db.close()

    def populate_table(self, doctors):

        specialty = self.filter_bar.value("specialty")
        status = self.filter_bar.value("status")

        doctors = [
            d for d in doctors
            if (specialty is None or d.specialty == specialty)
            and (status is None or bool(d.active) == status)
        ]

        self._render_doctors(doctors)

    def _render_doctors(self, doctors):

        rows = []
        ids = []

        for doctor in doctors:

            status_item = QTableWidgetItem(
                "Active" if doctor.active else "Inactive"
            )

            background, text_color = STATUS_COLORS[
                "Completed" if doctor.active else "Cancelled"
            ]

            status_item.setBackground(QColor(background))
            status_item.setForeground(QColor(text_color))

            rows.append(
                [
                    doctor.doctor_code,
                    f"{doctor.first_name} {doctor.last_name}",
                    doctor.specialty or "",
                    doctor.phone or "",
                    doctor.email or "",
                    status_item
                ]
            )

            ids.append(doctor.id)

        self.doctors_table.fill(rows, ids)

        self.update_status_button()

    # ==================================================
    # SELECTION
    # ==================================================

    def get_selected_doctor_code(self):

        code = self.doctors_table.selected_text(0)

        if not code:

            QMessageBox.warning(
                self,
                "No Doctor Selected",
                "Please select a doctor first."
            )

            return None

        return code

    def update_status_button(self):

        status = self.doctors_table.selected_text(5)

        if status == "Inactive":

            self.status_button.setText("Activate")

        else:

            self.status_button.setText("Deactivate")

    # ==================================================
    # ADD
    # ==================================================

    def add_doctor(self):

        self.add_doctor_window = AddDoctorWindow(
            self.doctor_added
        )

        self.add_doctor_window.show()

    def doctor_added(self, doctor_code):

        self.load_doctors()

        answer = QMessageBox.question(
            self,
            "Doctor Saved",
            f"Doctor {doctor_code} was created.\n\n"
            f"Set up the weekly schedule now? Until a schedule "
            f"exists, no appointment times are available for "
            f"this doctor."
        )

        if answer == QMessageBox.StandardButton.Yes:

            self.open_doctor_by_code(
                doctor_code,
                SCHEDULE_TAB
            )

    # ==================================================
    # EDIT / OPEN
    # ==================================================

    def edit_selected_doctor(self):

        doctor_code = self.get_selected_doctor_code()

        if not doctor_code:
            return

        self.open_doctor_by_code(doctor_code)

    def open_doctor(self, row, column):

        item = self.doctors_table.item(row, 0)

        if not item:
            return

        self.open_doctor_by_code(item.text())

    def open_doctor_by_code(self, doctor_code, tab=None):

        db = SessionLocal()

        try:

            doctor = get_doctor_by_code(
                db,
                doctor_code
            )

            if not doctor:

                QMessageBox.warning(
                    self,
                    "Doctor Not Found",
                    "The selected doctor could not be found."
                )

                return

            self.details_window = DoctorDetailsWindow(
                doctor,
                self.load_doctors
            )

            if tab is not None:

                self.details_window.tabs.setCurrentIndex(tab)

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
    # ACTIVATE / DEACTIVATE
    # ==================================================

    def toggle_selected_active(self):

        doctor_code = self.get_selected_doctor_code()

        if not doctor_code:
            return

        db = SessionLocal()

        try:

            doctor = get_doctor_by_code(
                db,
                doctor_code
            )

            if not doctor:

                QMessageBox.warning(
                    self,
                    "Doctor Not Found",
                    "The selected doctor could not be found."
                )

                return

            activating = not doctor.active

            name = f"Dr. {doctor.first_name} {doctor.last_name}"

            if activating:

                message = f"Activate {name}?"

            else:

                message = (
                    f"Deactivate {name}?\n\n"
                    f"Inactive doctors cannot be booked for new "
                    f"appointments."
                )

                upcoming = [
                    a for a in get_doctor_appointments(db, doctor.id)
                    if a.status == "Scheduled"
                    and a.appointment_date >= datetime.now()
                ]

                if upcoming:

                    message += (
                        f"\n\nThis doctor still has {len(upcoming)} "
                        f"upcoming scheduled appointment(s). They "
                        f"stay in the appointments list."
                    )

            answer = QMessageBox.question(
                self,
                "Activate Doctor" if activating else "Deactivate Doctor",
                message
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

            update_doctor(
                db=db,
                doctor=doctor,
                first_name=doctor.first_name,
                last_name=doctor.last_name,
                specialty=doctor.specialty or "",
                phone=doctor.phone or "",
                email=doctor.email or "",
                active=activating
            )

            self.load_doctors()

        except Exception as e:

            db.rollback()

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()
