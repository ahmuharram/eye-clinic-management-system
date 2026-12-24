from PyQt6.QtCore import Qt, QSettings, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services.doctor_service import get_active_doctors
from backend.services.waiting_service import (
    IN_CONSULTATION,
    WAITING,
    assign_doctor,
    back_to_waiting,
    call_in,
    check_in,
    check_in_appointment,
    finish,
    get_expected_today,
    get_queue,
    get_queue_stats,
    leave_queue,
    set_urgent,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.stat_card import StatCard
from frontend.widgets.theme import DANGER, SUCCESS, WARNING
from frontend.windows.add_patient_window import AddPatientWindow
from frontend.windows.check_in_dialog import CheckInDialog
from frontend.windows.reminders_dialog import RemindersDialog

LONG_WAIT_MINUTES = 30
REFRESH_MS = 30_000


def _wait_text(minutes):

    if minutes < 60:
        return f"{minutes} min"

    return f"{minutes // 60} h {minutes % 60:02d} min"


def _cell(text, key, colours=None):

    item = SortableItem(text, key)

    if colours:
        item.setBackground(QColor(colours[0]))
        item.setForeground(QColor(colours[1]))

    return item


class WaitingPage(QWidget):

    """Who has arrived, who is next, who is with the doctor."""

    def __init__(self):
        super().__init__()

        self.rows = {}
        self.expected = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        # ---------- header ----------

        header = QHBoxLayout()

        title = QLabel("Waiting Room")
        title.setObjectName("page_title")
        header.addWidget(title)

        header.addStretch()

        self.reminders_button = QPushButton("WhatsApp Reminders")
        self.reminders_button.setToolTip(
            "Remind tomorrow's patients about their appointment"
        )
        self.reminders_button.clicked.connect(self.open_reminders)
        self.reminders_button.setVisible(can("reminders"))
        header.addWidget(self.reminders_button)

        self.walk_in_button = QPushButton("＋ Walk-in Patient")
        self.walk_in_button.setToolTip(
            "A new patient without an appointment: register them, "
            "then they join the queue straight away"
        )
        self.walk_in_button.clicked.connect(self.walk_in)
        self.walk_in_button.setVisible(
            can("waiting.checkin") and can("patients.create")
        )
        header.addWidget(self.walk_in_button)

        self.check_in_button = QPushButton("＋ Check In Patient")
        self.check_in_button.setToolTip(
            "A patient who is already registered (search by name, phone, "
            "ID or code)"
        )
        self.check_in_button.clicked.connect(self.check_in_patient)
        self.check_in_button.setVisible(can("waiting.checkin"))
        header.addWidget(self.check_in_button)

        layout.addLayout(header)

        # ---------- figures ----------

        cards = QHBoxLayout()
        cards.setSpacing(12)

        self.cards = {}

        for key, label, icon in (
            ("waiting", "Waiting", "🪑"),
            ("in_consultation", "With Doctor", "🩺"),
            ("seen", "Seen Today", "✅"),
            ("longest_wait", "Longest Wait", "⏱"),
            ("average_wait", "Average Wait", "📈"),
        ):
            card = StatCard(label, 0, icon)
            self.cards[key] = card
            cards.addWidget(card)

        layout.addLayout(cards)

        # ---------- expected today (appointments) ----------

        expected_row = QHBoxLayout()

        self.expected_label = QLabel("Expected today")
        self.expected_label.setObjectName("section_title")
        expected_row.addWidget(self.expected_label)

        expected_row.addStretch()

        self.arrived_button = QPushButton("Arrived - Check In")
        self.arrived_button.setEnabled(False)
        self.arrived_button.clicked.connect(self.check_in_expected)
        self.arrived_button.setVisible(can("waiting.checkin"))
        expected_row.addWidget(self.arrived_button)

        layout.addLayout(expected_row)

        self.expected_table = DataTable(
            ["Time", "Patient", "Code", "Doctor", "Note"]
        )
        self.expected_table.setMaximumHeight(190)
        self.expected_table.itemSelectionChanged.connect(
            lambda: self.arrived_button.setEnabled(
                self.expected_table.selected_id() in self.expected
            )
        )
        self.expected_table.itemDoubleClicked.connect(
            lambda _i: self.check_in_expected()
        )
        layout.addWidget(self.expected_table)

        # ---------- filters ----------

        filters = QHBoxLayout()

        filters.addWidget(QLabel("Doctor"))

        self.doctor_combo = QComboBox()
        self.doctor_combo.currentIndexChanged.connect(self._doctor_changed)
        filters.addWidget(self.doctor_combo)

        self.finished_box = QCheckBox("Show finished")
        self.finished_box.toggled.connect(self.refresh)
        filters.addWidget(self.finished_box)

        filters.addStretch()

        self.count_label = QLabel("")
        self.count_label.setObjectName("secondary_text")
        filters.addWidget(self.count_label)

        layout.addLayout(filters)

        # ---------- queue ----------

        self.table = DataTable(
            ["#", "Patient", "Code", "Doctor", "Reason", "Arrived",
             "Waiting", "Status", "Note"]
        )
        self.table.itemSelectionChanged.connect(self._update_buttons)
        self.table.itemDoubleClicked.connect(lambda _i: self.primary_action())
        layout.addWidget(self.table, 1)

        # ---------- actions ----------

        actions = QHBoxLayout()

        def add(text, handler, permissions):

            button = QPushButton(text)
            button.clicked.connect(handler)
            button.setVisible(any(can(p) for p in permissions))
            actions.addWidget(button)

            return button

        serve = ("waiting.serve",)
        either = ("waiting.checkin", "waiting.serve")

        self.call_button = add("Call In", self.call_selected, serve)
        self.finish_button = add("Finish", self.finish_selected, serve)
        self.back_button = add("Back to Waiting", self.return_selected, serve)
        self.urgent_button = add("Mark Urgent", self.toggle_urgent, either)
        self.doctor_button = add("Change Doctor", self.change_doctor, either)

        actions.addStretch()

        self.remove_button = add(
            "Patient Left", self.remove_selected, ("waiting.checkin",)
        )

        layout.addLayout(actions)

        self._loading = True
        self._load_doctors()
        self._loading = False

        self._update_buttons()

        # the waiting minutes change even when nobody saves anything
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(REFRESH_MS)

        self.refresh()

    # ==================================================
    # Loading
    # ==================================================

    def _settings(self):

        return QSettings("EyeClinic", "Clinic")

    def _load_doctors(self):

        remembered = self._settings().value("waiting_doctor", None)

        try:
            remembered = int(remembered) if remembered not in (None, "") \
                else None
        except (TypeError, ValueError):
            remembered = None

        current = self.doctor_combo.currentData()

        db = SessionLocal()

        try:

            self.doctor_combo.blockSignals(True)
            self.doctor_combo.clear()
            self.doctor_combo.addItem("All doctors", None)

            for doctor in get_active_doctors(db):
                self.doctor_combo.addItem(
                    f"Dr. {doctor.first_name} {doctor.last_name}", doctor.id
                )

        except Exception:
            pass

        finally:
            db.close()
            self.doctor_combo.blockSignals(False)

        index = self.doctor_combo.findData(
            current if current is not None else remembered
        )

        self.doctor_combo.setCurrentIndex(max(index, 0))

    def _doctor_changed(self):

        if self._loading:
            return

        # a doctor's own computer opens on that doctor next time
        self._settings().setValue(
            "waiting_doctor", self.doctor_combo.currentData() or ""
        )

        self.refresh()

    def _tick(self):

        if self.isVisible():
            self.refresh()

    def refresh(self, *_):

        db = SessionLocal()

        try:

            doctor_id = self.doctor_combo.currentData()

            queue = get_queue(
                db, doctor_id=doctor_id,
                include_finished=self.finished_box.isChecked()
            )

            stats = get_queue_stats(db)

            expected = get_expected_today(db)

        except Exception as error:

            QMessageBox.warning(self, "Waiting Room", str(error))
            return

        finally:
            db.close()

        selected = self.table.selected_id()

        self.rows = {row["id"]: row for row in queue}

        table_rows = []

        for position, row in enumerate(queue):

            status = row["status"]
            waiting = status == WAITING

            colours = (
                SUCCESS if status == IN_CONSULTATION
                else DANGER if row["urgent"] and waiting
                else None
            )

            wait_colours = (
                WARNING if waiting and row["waited"] >= LONG_WAIT_MINUTES
                else None
            )

            arrived = row["arrived_at"]

            table_rows.append([
                _cell(row["ticket_text"], position, colours),
                _cell(("⚠ " if row["urgent"] and waiting else "")
                      + row["patient"], position, colours),
                row["patient_code"],
                row["doctor"] or "-",
                row["reason"],
                (f"{arrived.astimezone():%H:%M}" if arrived else "",
                 arrived.timestamp() if arrived else 0),
                _cell(_wait_text(row["waited"]), row["waited"], wait_colours),
                _cell(status, position, colours),
                row["note"],
            ])

        self._fill_expected(expected)

        self.table.fill(table_rows, ids=[row["id"] for row in queue])

        self.table.sort_by(0, ascending=True)

        if selected in self.rows:
            self._select(selected)

        for key, card in self.cards.items():

            value = stats.get(key, 0)

            card.set_value(
                f"{value} min" if key in ("longest_wait", "average_wait")
                else value
            )

        self.count_label.setText(f"{stats['waiting']} waiting")

        self._update_buttons()

    def _fill_expected(self, expected):

        selected = self.expected_table.selected_id()

        self.expected = {row["appointment_id"]: row for row in expected}

        self.expected_table.fill(
            [
                [
                    (f"{row['time']:%H:%M}", row["time"].timestamp()),
                    row["patient"],
                    row["patient_code"],
                    row["doctor"] or "-",
                    row["note"],
                ]
                for row in expected
            ],
            ids=[row["appointment_id"] for row in expected]
        )

        self.expected_label.setText(
            f"Expected today ({len(expected)} not arrived yet)"
        )

        if selected in self.expected:
            for index in range(self.expected_table.rowCount()):
                item = self.expected_table.item(index, 0)
                if item and item.data(Qt.ItemDataRole.UserRole) == selected:
                    self.expected_table.selectRow(index)
                    break

        self.arrived_button.setEnabled(
            self.expected_table.selected_id() in self.expected
        )

    def _select(self, entry_id):

        for row in range(self.table.rowCount()):

            item = self.table.item(row, 0)

            if item and item.data(Qt.ItemDataRole.UserRole) == entry_id:
                self.table.selectRow(row)
                return

    # ==================================================
    # Buttons
    # ==================================================

    def _current(self):

        entry_id = self.table.selected_id()

        return self.rows.get(entry_id) if entry_id is not None else None

    def _update_buttons(self):

        row = self._current()

        status = row["status"] if row else None

        self.call_button.setEnabled(status == WAITING)
        self.finish_button.setEnabled(status == IN_CONSULTATION)
        self.back_button.setEnabled(status == IN_CONSULTATION)
        self.urgent_button.setEnabled(status == WAITING)
        self.doctor_button.setEnabled(status == WAITING)
        self.remove_button.setEnabled(status == WAITING)

        self.urgent_button.setText(
            "Remove Urgent" if row and row["urgent"] else "Mark Urgent"
        )

    def _run(self, action, *args, title="Waiting Room"):

        db = SessionLocal()

        try:
            result = action(db, *args)

        except Exception as error:

            db.rollback()
            QMessageBox.warning(self, title, str(error))
            return None

        finally:
            db.close()

        self.refresh()

        return result

    def primary_action(self):

        """Double-click: call a waiting patient, finish one with the doctor."""

        row = self._current()

        if not row:
            return

        if row["status"] == WAITING and can("waiting.serve"):
            self.call_selected()

        elif row["status"] == IN_CONSULTATION and can("waiting.serve"):
            self.finish_selected()

    def check_in_expected(self):

        """One click: the selected appointment's patient has arrived."""

        appointment_id = self.expected_table.selected_id()

        if appointment_id not in self.expected \
                or not can("waiting.checkin"):
            return

        entry = self._run(
            lambda db: check_in_appointment(db, appointment_id),
            title="Check In"
        )

        if entry is not None:
            self._select(entry.id)

    def walk_in(self):

        """A new patient without an appointment: register, then queue."""

        doctor_id = self.doctor_combo.currentData()

        def arrived(patient_id):

            entry = self._run(
                lambda db: check_in(db, patient_id, doctor_id=doctor_id),
                title="Check In"
            )

            if entry is not None:
                self._select(entry.id)

        self.walk_in_window = AddPatientWindow(
            self.refresh, created_callback=arrived
        )

        self.walk_in_window.show()

    def check_in_patient(self):

        dialog = CheckInDialog(self, self.doctor_combo.currentData())

        if dialog.exec() != CheckInDialog.DialogCode.Accepted:
            return

        entry = self._run(
            lambda db: check_in(db, **dialog.result_values), title="Check In"
        )

        if entry is not None:
            self._select(entry.id)

    def _ask_doctor(self):

        db = SessionLocal()

        try:
            doctors = [
                (f"Dr. {d.first_name} {d.last_name}", d.id)
                for d in get_active_doctors(db)
            ]
        finally:
            db.close()

        if not doctors:
            QMessageBox.information(self, "Doctor", "There are no doctors yet.")
            return None

        name, ok = QInputDialog.getItem(
            self, "Doctor", "Which doctor is seeing this patient?",
            [n for n, _ in doctors], 0, False
        )

        if not ok:
            return None

        return dict(doctors)[name]

    def call_selected(self):

        row = self._current()

        if not row or row["status"] != WAITING:
            return

        doctor_id = row["doctor_id"] or self.doctor_combo.currentData()

        if doctor_id is None:

            doctor_id = self._ask_doctor()

            if doctor_id is None:
                return

        self._run(lambda db: call_in(db, row["id"], doctor_id), title="Call In")

    def finish_selected(self):

        row = self._current()

        if row and row["status"] == IN_CONSULTATION:
            self._run(lambda db: finish(db, row["id"]), title="Finish")

    def return_selected(self):

        row = self._current()

        if row and row["status"] == IN_CONSULTATION:
            self._run(lambda db: back_to_waiting(db, row["id"]))

    def toggle_urgent(self):

        row = self._current()

        if row and row["status"] == WAITING:
            self._run(lambda db: set_urgent(db, row["id"], not row["urgent"]))

    def change_doctor(self):

        row = self._current()

        if not row or row["status"] != WAITING:
            return

        doctor_id = self._ask_doctor()

        if doctor_id is not None:
            self._run(lambda db: assign_doctor(db, row["id"], doctor_id))

    def remove_selected(self):

        row = self._current()

        if not row or row["status"] != WAITING:
            return

        reason, ok = QInputDialog.getText(
            self, "Patient Left",
            f"Remove {row['patient']} from the queue?\nReason (optional):"
        )

        if ok:
            self._run(lambda db: leave_queue(db, row["id"], reason))

    def open_reminders(self):

        RemindersDialog(self).exec()
