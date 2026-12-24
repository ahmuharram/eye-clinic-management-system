from datetime import datetime, date, timedelta

from PyQt6.QtWidgets import (
    QWidget,
    QFrame,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QComboBox,
    QCompleter,
    QCalendarWidget,
    QTextEdit,
    QPushButton,
    QMessageBox,
    QTableWidgetItem,
    QHeaderView,
    QScrollArea,
    QButtonGroup,
    QSizePolicy
)
from PyQt6.QtCore import Qt, QDate
from PyQt6.QtGui import QColor

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.patient_service import (
    get_all_patients
)

from backend.services.doctor_service import (
    get_all_doctors,
    get_active_doctors
)

from backend.services.appointment_service import (
    create_appointment,
    get_all_appointments,
    get_appointment_by_id,
    update_appointment
)

from backend.services.schedule_service import (
    get_available_slots
)

from frontend.widgets.filter_bar import FilterBar
from frontend.widgets.data_table import DataTable

from frontend.windows.appointment_details_window import (
    AppointmentDetailsWindow
)

from frontend.widgets.theme import (
    PRIMARY,
    PRIMARY_DARK,
    PRIMARY_SOFT,
    PRIMARY_BORDER,
    PRIMARY_TEXT,
    TEXT,
    MUTED,
    DISABLED,
    BORDER,
    SURFACE,
    HEADER_BG,
    STATUS_COLORS,
    app_palette
)


SLOT_COLUMNS = 3


PAGE_QSS = f"""
QLabel {{
    background: transparent;
    border: none;
    color: {TEXT};
}}

QLabel#page_title {{
    font-size: 18px;
    font-weight: 700;
}}

QLabel#field_label {{
    color: {MUTED};
    font-size: 12px;
    font-weight: 600;
    padding-top: 6px;
}}

QLabel#hint {{
    color: {MUTED};
}}

QLabel#selected_label {{
    background: {HEADER_BG};
    color: {MUTED};
    border-radius: 8px;
    padding: 9px 12px;
}}

QLabel#selected_label[picked="true"] {{
    background: {PRIMARY_SOFT};
    color: {PRIMARY_TEXT};
    font-weight: 600;
}}

QFrame#card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}

QScrollArea#slots_scroll {{
    background: transparent;
    border: none;
}}

QScrollArea#slots_scroll QWidget#qt_scrollarea_viewport {{
    background: transparent;
}}

QWidget#slots_container {{
    background: transparent;
}}

QPushButton#slot_button {{
    background: {SURFACE};
    color: {PRIMARY};
    border: 1px solid {PRIMARY_BORDER};
    border-radius: 8px;
    padding: 8px 0px;
    font-weight: 600;
}}

QPushButton#slot_button:hover {{
    background: {PRIMARY_SOFT};
}}

QPushButton#slot_button:checked {{
    background: {PRIMARY};
    color: #FFFFFF;
    border: 1px solid {PRIMARY};
}}

QPushButton#slot_button:disabled {{
    background: {HEADER_BG};
    color: {DISABLED};
    border: 1px solid {BORDER};
}}

QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background: {HEADER_BG};
}}

QCalendarWidget QToolButton {{
    color: {TEXT};
    background: transparent;
    border: none;
    font-weight: 600;
    padding: 4px 8px;
}}

QCalendarWidget QToolButton:hover {{
    background: {PRIMARY_SOFT};
    border-radius: 6px;
}}

QCalendarWidget QMenu {{
    background: {SURFACE};
    color: {TEXT};
}}

QCalendarWidget QSpinBox {{
    background: {SURFACE};
    color: {TEXT};
}}

QCalendarWidget QAbstractItemView:enabled {{
    background: {SURFACE};
    color: {TEXT};
    selection-background-color: {PRIMARY};
    selection-color: #FFFFFF;
}}

QCalendarWidget QAbstractItemView:disabled {{
    color: {DISABLED};
}}
"""


class AppointmentsPage(QWidget):

    def __init__(self):

        super().__init__()

        self.details_window = None

        self.selected_slot = None
        self.slot_map = {}

        self.setPalette(app_palette())
        self.setStyleSheet(PAGE_QSS)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        # ==================================================
        # LEFT CARD: BOOKING
        # ==================================================

        left_card = QFrame()
        left_card.setObjectName("card")
        left_card.setMinimumWidth(440)
        left_card.setMaximumWidth(540)

        left = QVBoxLayout(left_card)
        left.setContentsMargins(18, 16, 18, 16)
        left.setSpacing(4)

        title = QLabel("New Appointment")
        title.setObjectName("page_title")
        left.addWidget(title)

        # ---------- Patient (searchable) ----------

        left.addWidget(self.field_label("Patient"))

        self.patient_combo = QComboBox()
        self.patient_combo.setEditable(True)
        self.patient_combo.setInsertPolicy(
            QComboBox.InsertPolicy.NoInsert
        )
        self.patient_combo.lineEdit().setPlaceholderText(
            "Type a name, phone, national ID or patient code..."
        )

        completer = self.patient_combo.completer()
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(
            Qt.CaseSensitivity.CaseInsensitive
        )
        completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion
        )

        left.addWidget(self.patient_combo)

        # ---------- Doctor ----------

        left.addWidget(self.field_label("Doctor"))

        self.doctor_combo = QComboBox()
        self.doctor_combo.currentIndexChanged.connect(
            self.refresh_slots
        )
        left.addWidget(self.doctor_combo)

        # ---------- Visit type ----------

        left.addWidget(self.field_label("Visit type"))

        self.type_combo = QComboBox()
        self.type_combo.addItems(["Consultation", "Follow-up"])
        left.addWidget(self.type_combo)

        # ---------- Date and time, side by side ----------

        pick_row = QHBoxLayout()
        pick_row.setSpacing(16)

        date_column = QVBoxLayout()
        date_column.setSpacing(4)

        date_column.addWidget(self.field_label("Date"))

        self.calendar = QCalendarWidget()
        self.calendar.setMinimumDate(QDate.currentDate())
        self.calendar.setMinimumHeight(240)
        self.calendar.setMaximumHeight(300)
        self.calendar.setGridVisible(False)
        self.calendar.setVerticalHeaderFormat(
            QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader
        )
        self.calendar.selectionChanged.connect(
            self.refresh_slots
        )

        date_column.addWidget(self.calendar)
        date_column.addStretch(1)

        pick_row.addLayout(date_column, 5)

        time_column = QVBoxLayout()
        time_column.setSpacing(4)

        time_column.addWidget(self.field_label("Available times"))

        self.slots_message = QLabel("")
        self.slots_message.setObjectName("hint")
        self.slots_message.setWordWrap(True)
        time_column.addWidget(self.slots_message)

        self.slots_container = QWidget()
        self.slots_container.setObjectName("slots_container")

        self.slots_grid = QGridLayout(self.slots_container)
        self.slots_grid.setContentsMargins(0, 0, 0, 0)
        self.slots_grid.setSpacing(8)
        self.slots_grid.setAlignment(Qt.AlignmentFlag.AlignTop)

        for column in range(SLOT_COLUMNS):
            self.slots_grid.setColumnStretch(column, 1)

        scroll = QScrollArea()
        scroll.setObjectName("slots_scroll")
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        scroll.setWidget(self.slots_container)
        scroll.setMinimumHeight(240)
        scroll.setMaximumHeight(300)

        time_column.addWidget(scroll, 1)

        pick_row.addLayout(time_column, 4)

        left.addLayout(pick_row)

        self.slot_group = QButtonGroup(self)
        self.slot_group.setExclusive(True)
        self.slot_group.buttonClicked.connect(
            self.slot_selected
        )

        # ---------- Selected time ----------

        self.selected_label = QLabel("")
        self.selected_label.setObjectName("selected_label")
        self.selected_label.setWordWrap(True)

        left.addSpacing(6)
        left.addWidget(self.selected_label)

        self.set_selected_text("Pick a time slot", False)

        # ---------- Notes ----------

        left.addWidget(self.field_label("Notes"))

        self.notes_input = QTextEdit()
        self.notes_input.setMaximumHeight(70)
        self.notes_input.setPlaceholderText(
            "Optional notes for this appointment..."
        )
        left.addWidget(self.notes_input)

        # ---------- Book ----------

        left.addSpacing(8)

        book_button = QPushButton("Book Appointment")
        book_button.clicked.connect(
            self.save_appointment
        )
        left.addWidget(book_button)

        left.addStretch(1)

        left_card.setVisible(can("appointments.create"))

        root.addWidget(left_card, 0)

        # ==================================================
        # RIGHT CARD: APPOINTMENTS LIST
        # ==================================================

        right_card = QFrame()
        right_card.setObjectName("card")

        right = QVBoxLayout(right_card)
        right.setContentsMargins(18, 16, 18, 16)
        right.setSpacing(10)

        header_row = QHBoxLayout()

        list_title = QLabel("Appointments")
        list_title.setObjectName("page_title")
        header_row.addWidget(list_title)

        self.count_label = QLabel("")
        self.count_label.setObjectName("hint")
        header_row.addWidget(self.count_label)

        header_row.addStretch()

        right.addLayout(header_row)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by patient (name, phone, ID), doctor, status or notes..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMinimumWidth(90)
        self.search_input.textChanged.connect(
            self.load_appointments
        )
        toolbar.addWidget(self.search_input, 1)

        self.range_combo = QComboBox()
        self.range_combo.addItems(
            ["Upcoming", "Today", "All"]
        )
        self.range_combo.currentIndexChanged.connect(
            self.range_changed
        )
        toolbar.addWidget(self.range_combo)

        self.filter_doctor_combo = QComboBox()
        self.filter_doctor_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.filter_doctor_combo.setMinimumContentsLength(7)
        self.filter_doctor_combo.currentIndexChanged.connect(
            self.load_appointments
        )
        toolbar.addWidget(self.filter_doctor_combo)

        self.edit_button = QPushButton(
            "Edit" if can("appointments.edit") else "View"
        )
        self.edit_button.clicked.connect(
            self.edit_selected_appointment
        )
        toolbar.addWidget(self.edit_button)

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(
            self.cancel_selected_appointment
        )
        self.cancel_button.setVisible(can("appointments.edit"))
        toolbar.addWidget(self.cancel_button)

        refresh_button = QPushButton("Refresh")
        refresh_button.clicked.connect(
            self.reload_all
        )
        toolbar.addWidget(refresh_button)

        right.addLayout(toolbar)

        self.filter_bar = FilterBar()
        self.filter_bar.add_choice(
            "status", "Status",
            [("Scheduled", "Scheduled"), ("Completed", "Completed"),
             ("Cancelled", "Cancelled"), ("No Show", "No Show"),
             ("Overdue (not closed)", "Overdue")]
        )
        self.filter_bar.add_choice(
            "type", "Type",
            [("Consultation", "Consultation"), ("Follow-up", "Follow-up")]
        )
        self.filter_bar.add_date_range("date", "Date")
        self.filter_bar.changed.connect(self.load_appointments)
        right.addWidget(self.filter_bar)

        self.appointments_table = DataTable(
            [
                "Patient",
                "Doctor",
                "Date",
                "Duration",
                "Type",
                "Status",
                "Notes"
            ]
        )

        header = self.appointments_table.horizontalHeader()

        for column in range(6):

            header.setSectionResizeMode(
                column,
                QHeaderView.ResizeMode.ResizeToContents
            )

        header.setSectionResizeMode(
            6,
            QHeaderView.ResizeMode.Stretch
        )

        # Newest first only when showing everything
        self.appointments_table.sort_by(2, ascending=True)

        self.appointments_table.cellDoubleClicked.connect(
            self.open_appointment
        )

        right.addWidget(self.appointments_table, 1)

        hint = QLabel("Double-click an appointment to open it.")
        hint.setObjectName("hint")
        right.addWidget(hint)

        root.addWidget(right_card, 1)

        self.reload_all()

    # ======================================================
    # Helpers
    # ======================================================

    @staticmethod
    def field_label(text):

        label = QLabel(text)
        label.setObjectName("field_label")

        return label

    def set_selected_text(self, text, picked):

        self.selected_label.setText(text)

        self.selected_label.setProperty("picked", picked)

        style = self.selected_label.style()

        style.unpolish(self.selected_label)
        style.polish(self.selected_label)

    # ======================================================
    # Reloading
    # ======================================================

    def showEvent(self, event):

        super().showEvent(event)

        self.reload_all()

    def reload_all(self):

        self.load_patients()
        self.load_doctors()
        self.load_appointments()
        self.refresh_slots()

    def load_patients(self):

        current_text = self.patient_combo.currentText()

        db = SessionLocal()

        try:

            patients = get_all_patients(db)

            self.patient_combo.clear()

            for patient in patients:

                label = (
                    f"{patient.patient_code} - "
                    f"{patient.first_name} "
                    f"{patient.last_name}"
                )

                if patient.phone:
                    label += f" - {patient.phone}"

                if patient.national_id:
                    label += f" - ID {patient.national_id}"

                self.patient_combo.addItem(
                    label,
                    patient.id
                )

        finally:

            db.close()

        index = self.patient_combo.findText(
            current_text,
            Qt.MatchFlag.MatchExactly
        )

        self.patient_combo.setCurrentIndex(index)

        if index < 0:
            self.patient_combo.clearEditText()

    def load_doctors(self):

        booking_id = self.doctor_combo.currentData()
        filter_id = self.filter_doctor_combo.currentData()

        self.doctor_combo.blockSignals(True)
        self.filter_doctor_combo.blockSignals(True)

        db = SessionLocal()

        try:

            self.doctor_combo.clear()
            self.filter_doctor_combo.clear()

            self.filter_doctor_combo.addItem(
                "All doctors",
                None
            )

            for doctor in get_active_doctors(db):

                self.doctor_combo.addItem(
                    self.doctor_label(doctor),
                    doctor.id
                )

            for doctor in get_all_doctors(db):

                self.filter_doctor_combo.addItem(
                    self.doctor_label(doctor),
                    doctor.id
                )

        finally:

            db.close()

        if booking_id is not None:

            index = self.doctor_combo.findData(booking_id)

            if index >= 0:
                self.doctor_combo.setCurrentIndex(index)

        if filter_id is not None:

            index = self.filter_doctor_combo.findData(filter_id)

            if index >= 0:
                self.filter_doctor_combo.setCurrentIndex(index)

        self.doctor_combo.blockSignals(False)
        self.filter_doctor_combo.blockSignals(False)

    @staticmethod
    def doctor_label(doctor):

        label = f"Dr. {doctor.first_name} {doctor.last_name}"

        if doctor.specialty:
            label += f" - {doctor.specialty}"

        return label

    # ======================================================
    # Slots
    # ======================================================

    def clear_slots(self):

        for button in list(self.slot_group.buttons()):

            self.slot_group.removeButton(button)
            button.setParent(None)
            button.deleteLater()

        self.slot_map = {}
        self.selected_slot = None

        self.set_selected_text("Pick a time slot", False)

    def refresh_slots(self):

        self.clear_slots()

        doctor_id = self.doctor_combo.currentData()

        if doctor_id is None:

            self.set_slots_message("Select a doctor first.")

            return

        day = self.calendar.selectedDate().toPyDate()

        db = SessionLocal()

        try:

            slots = get_available_slots(
                db,
                doctor_id,
                day
            )

        except Exception as e:

            # Never let an error here abort the whole app
            self.set_slots_message(
                f"Could not load time slots: {e}"
            )

            return

        finally:

            db.close()

        slots = [
            slot for slot in slots
            if slot["reason"] != "Past"
        ]

        if not slots:

            self.set_slots_message(
                "No slots on this day. The doctor may not work "
                "this day, may be on time off, or has no "
                "schedule set yet."
            )

            return

        if any(slot["available"] for slot in slots):

            self.set_slots_message("")

        else:

            self.set_slots_message(
                "All slots on this day are booked."
            )

        for index, slot in enumerate(slots):

            button = QPushButton(
                slot["start"].strftime("%H:%M")
            )

            button.setObjectName("slot_button")
            button.setCheckable(True)
            button.setEnabled(slot["available"])
            button.setMinimumHeight(36)
            button.setSizePolicy(
                QSizePolicy.Policy.Expanding,
                QSizePolicy.Policy.Fixed
            )
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            if not slot["available"]:
                button.setToolTip(slot["reason"])

            self.slot_group.addButton(button)

            self.slot_map[button] = slot

            self.slots_grid.addWidget(
                button,
                index // SLOT_COLUMNS,
                index % SLOT_COLUMNS
            )

    def set_slots_message(self, text):

        self.slots_message.setText(text)
        self.slots_message.setVisible(bool(text))

    def slot_selected(self, button):

        slot = self.slot_map.get(button)

        if not slot:
            return

        self.selected_slot = slot

        start = slot["start"]
        end = slot["end"]

        minutes = int(
            (end - start).total_seconds() // 60
        )

        self.set_selected_text(
            f"{start:%A, %d %B %Y}  |  "
            f"{start:%H:%M} - {end:%H:%M}  ({minutes} min)",
            True
        )

    # ======================================================
    # Booking
    # ======================================================

    def selected_patient_id(self):

        text = self.patient_combo.currentText().strip()

        index = self.patient_combo.findText(
            text,
            Qt.MatchFlag.MatchExactly
        )

        if index < 0:
            return None

        return self.patient_combo.itemData(index)

    def save_appointment(self):

        patient_id = self.selected_patient_id()

        if patient_id is None:

            QMessageBox.warning(
                self,
                "Patient Required",
                "Please choose a patient from the list."
            )

            self.patient_combo.setFocus()

            return

        doctor_id = self.doctor_combo.currentData()

        if doctor_id is None:

            QMessageBox.warning(
                self,
                "Doctor Required",
                "Please choose a doctor."
            )

            return

        if self.selected_slot is None:

            QMessageBox.warning(
                self,
                "Time Required",
                "Please pick a time slot."
            )

            return

        start = self.selected_slot["start"]
        end = self.selected_slot["end"]

        minutes = int(
            (end - start).total_seconds() // 60
        )

        db = SessionLocal()

        try:

            create_appointment(
                db=db,
                patient_id=patient_id,
                doctor_id=doctor_id,
                appointment_date=start,
                duration_minutes=minutes,
                notes=self.notes_input.toPlainText(),
                appointment_type=self.type_combo.currentText()
            )

            QMessageBox.information(
                self,
                "Success",
                "Appointment booked."
            )

            self.patient_combo.setCurrentIndex(-1)
            self.patient_combo.clearEditText()
            self.type_combo.setCurrentIndex(0)
            self.notes_input.clear()

            self.load_appointments()
            self.refresh_slots()

        except Exception as e:

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

            # The slot may have just been taken; show fresh slots

            self.refresh_slots()

        finally:

            db.close()

    # ======================================================
    # Appointments list
    # ======================================================

    def range_changed(self):

        # Upcoming / Today: soonest first. All: newest first.
        self.appointments_table.sort_by(
            2,
            ascending=(self.range_combo.currentText() != "All")
        )

        self.load_appointments()

    def load_appointments(self):

        mode = self.range_combo.currentText()
        doctor_id = self.filter_doctor_combo.currentData()
        search = self.search_input.text().strip().lower()

        today_start = datetime.combine(
            date.today(),
            datetime.min.time()
        )

        tomorrow_start = today_start + timedelta(days=1)

        db = SessionLocal()

        try:

            rows = []
            ids = []

            for appointment in get_all_appointments(db):

                when = appointment.appointment_date

                if (
                        doctor_id is not None
                        and appointment.doctor_id != doctor_id
                ):
                    continue

                if (
                        mode == "Today"
                        and not (today_start <= when < tomorrow_start)
                ):
                    continue

                if mode == "Upcoming" and when < today_start:
                    continue

                wanted_status = self.filter_bar.value("status")
                kind = (
                    getattr(appointment, "appointment_type", None)
                    or "Consultation"
                )

                if wanted_status == "Overdue":
                    if not (
                            appointment.status == "Scheduled"
                            and when < datetime.now()
                    ):
                        continue
                elif (
                        wanted_status
                        and appointment.status != wanted_status
                ):
                    continue

                wanted_type = self.filter_bar.value("type")

                if wanted_type and kind != wanted_type:
                    continue

                if not self.filter_bar.matches_date("date", when):
                    continue

                patient_name = (
                    f"{appointment.patient.first_name} "
                    f"{appointment.patient.last_name}"
                )

                doctor_name = (
                    f"Dr. {appointment.doctor.first_name} "
                    f"{appointment.doctor.last_name}"
                )

                if search:

                    haystack = " ".join(
                        [
                            patient_name,
                            doctor_name,
                            appointment.status or "",
                            appointment.notes or "",
                            appointment.patient.phone or "",
                            appointment.patient.national_id or "",
                            appointment.patient.patient_code or ""
                        ]
                    ).lower()

                    if search not in haystack:
                        continue

                status = appointment.status

                if (
                        status == "Scheduled"
                        and when < datetime.now()
                ):
                    colors = STATUS_COLORS["Overdue"]

                else:
                    colors = STATUS_COLORS.get(
                        status,
                        STATUS_COLORS["Scheduled"]
                    )

                status_item = QTableWidgetItem(status)

                status_item.setBackground(QColor(colors[0]))
                status_item.setForeground(QColor(colors[1]))

                rows.append(
                    [
                        patient_name,
                        doctor_name,
                        (
                            when.strftime("%a %d %b %Y  %H:%M"),
                            when
                        ),
                        (
                            f"{appointment.duration_minutes} min",
                            appointment.duration_minutes
                        ),
                        getattr(
                            appointment, "appointment_type", None
                        ) or "Consultation",
                        status_item,
                        appointment.notes or ""
                    ]
                )

                ids.append(appointment.id)

            self.appointments_table.fill(rows, ids)

            self.count_label.setText(
                f"{len(rows)} shown"
            )

        finally:

            db.close()

    # ======================================================
    # Edit / cancel the selected appointment
    # ======================================================

    def edit_selected_appointment(self):

        appointment_id = self.appointments_table.selected_id()

        if appointment_id is None:

            QMessageBox.warning(
                self,
                "No Appointment Selected",
                "Please select an appointment first."
            )

            return

        self.open_appointment_by_id(appointment_id)

    def cancel_selected_appointment(self):

        appointment_id = self.appointments_table.selected_id()

        if appointment_id is None:

            QMessageBox.warning(
                self,
                "No Appointment Selected",
                "Please select an appointment first."
            )

            return

        db = SessionLocal()

        try:

            appointment = get_appointment_by_id(
                db,
                appointment_id
            )

            if not appointment:

                QMessageBox.warning(
                    self,
                    "Appointment Not Found",
                    "The selected appointment could not be found."
                )

                return

            if appointment.status != "Scheduled":

                QMessageBox.information(
                    self,
                    "Cannot Cancel",
                    f"This appointment is already "
                    f"{appointment.status.lower()}."
                )

                return

            who = (
                f"{appointment.patient.first_name} "
                f"{appointment.patient.last_name}"
            )

            when = appointment.appointment_date.strftime(
                "%a %d %b %Y at %H:%M"
            )

            answer = QMessageBox.question(
                self,
                "Cancel Appointment",
                f"Cancel the appointment of {who} on {when}?\n\n"
                f"The time slot becomes free again."
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

            update_appointment(
                db=db,
                appointment_id=appointment.id,
                status="Cancelled",
                notes=appointment.notes
            )

            self.load_appointments()
            self.refresh_slots()

        except Exception as e:

            db.rollback()

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()

    def open_appointment(
            self,
            row,
            column
    ):

        appointment_item = self.appointments_table.item(
            row,
            0
        )

        if not appointment_item:
            return

        self.open_appointment_by_id(
            appointment_item.data(Qt.ItemDataRole.UserRole)
        )

    def open_appointment_by_id(self, appointment_id):

        db = SessionLocal()

        try:

            appointment = get_appointment_by_id(
                db,
                appointment_id
            )

            if appointment:

                self.details_window = AppointmentDetailsWindow(
                    appointment,
                    self.reload_all
                )

                self.details_window.show()

        finally:

            db.close()
