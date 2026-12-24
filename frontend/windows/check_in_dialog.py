from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QVBoxLayout,
)

from backend.database.db import SessionLocal
from backend.services.doctor_service import get_active_doctors
from backend.services.patient_service import get_all_patients
from backend.services.waiting_service import (
    REASONS,
    get_today_appointment,
)


class CheckInDialog(QDialog):

    """Patient arrives: pick them, optionally a doctor, and add to the queue."""

    def __init__(self, parent=None, default_doctor_id=None):
        super().__init__(parent)

        self.setWindowTitle("Check In Patient")
        self.setMinimumWidth(500)

        self.appointment_id = None
        self.result_values = None

        layout = QVBoxLayout(self)

        form = QFormLayout()

        self.patient_combo = QComboBox()
        self.patient_combo.setEditable(True)
        self.patient_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.patient_combo.lineEdit().setPlaceholderText(
            "Type a name, phone, national ID or patient code..."
        )

        completer = self.patient_combo.completer()
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)

        form.addRow("Patient *", self.patient_combo)

        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("secondary_text")
        form.addRow("", self.hint)

        self.doctor_combo = QComboBox()
        form.addRow("Doctor", self.doctor_combo)

        self.reason_combo = QComboBox()
        self.reason_combo.addItems(REASONS)
        form.addRow("Reason", self.reason_combo)

        self.urgent_box = QCheckBox("Urgent (goes to the front of the queue)")
        form.addRow("", self.urgent_box)

        self.note_input = QLineEdit()
        self.note_input.setMaxLength(200)
        form.addRow("Note", self.note_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("Check In")
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._load(default_doctor_id)

        self.patient_combo.setCurrentIndex(-1)
        self.patient_combo.lineEdit().textChanged.connect(self._patient_typed)
        self.patient_combo.activated.connect(lambda _i: self._patient_chosen())
        self.patient_combo.setFocus()

    def _load(self, default_doctor_id):

        db = SessionLocal()

        try:

            for patient in get_all_patients(db):

                label = (
                    f"{patient.patient_code} - {patient.first_name} "
                    f"{patient.last_name or ''}".strip()
                )

                if patient.phone:
                    label += f" - {patient.phone}"

                if patient.national_id:
                    label += f" - ID {patient.national_id}"

                self.patient_combo.addItem(label, patient.id)

            self.doctor_combo.addItem("Any doctor (decide later)", None)

            for doctor in get_active_doctors(db):

                self.doctor_combo.addItem(
                    f"Dr. {doctor.first_name} {doctor.last_name}", doctor.id
                )

        finally:
            db.close()

        index = self.doctor_combo.findData(default_doctor_id)

        self.doctor_combo.setCurrentIndex(max(index, 0))

    def _patient_id(self):

        text = self.patient_combo.currentText().strip()

        index = self.patient_combo.findText(
            text, Qt.MatchFlag.MatchFixedString
        )

        return self.patient_combo.itemData(index) if index >= 0 else None

    def _patient_typed(self, _text):

        # only react once the typed text is exactly one patient
        if self._patient_id() is not None:
            self._patient_chosen()

    def _patient_chosen(self):

        patient_id = self._patient_id()

        self.appointment_id = None
        self.hint.setText("")

        if patient_id is None:
            return

        db = SessionLocal()

        try:
            appointment = get_today_appointment(db, patient_id)

            if appointment:

                self.appointment_id = appointment.id

                doctor_id = appointment.doctor_id

                self.hint.setText(
                    f"Has an appointment today at "
                    f"{appointment.appointment_date:%H:%M}."
                )

                index = self.doctor_combo.findData(doctor_id)

                if index >= 0:
                    self.doctor_combo.setCurrentIndex(index)

                kind = getattr(appointment, "appointment_type", None)

                if kind in REASONS:
                    self.reason_combo.setCurrentText(kind)

        except Exception:
            pass

        finally:
            db.close()

    def _accept(self):

        patient_id = self._patient_id()

        if patient_id is None:

            QMessageBox.warning(
                self, "Check In", "Please choose a patient from the list."
            )

            return

        self.result_values = {
            "patient_id": patient_id,
            "doctor_id": self.doctor_combo.currentData(),
            "appointment_id": self.appointment_id,
            "reason": self.reason_combo.currentText(),
            "urgent": self.urgent_box.isChecked(),
            "note": self.note_input.text(),
        }

        self.accept()
