from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QFormLayout,
    QPushButton,
    QMessageBox,
    QTextEdit,
    QComboBox
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.appointment_service import (
    update_appointment,
    delete_appointment
)

from frontend.widgets.theme import app_palette


class AppointmentDetailsWindow(QWidget):

    def __init__(
            self,
            appointment,
            refresh_callback=None
    ):
        super().__init__()

        self.setPalette(app_palette())

        # What the logged-in user may do in this window
        self.can_edit = can("appointments.edit")
        self.can_delete = can("appointments.delete")

        self.appointment = appointment

        self.refresh_callback = refresh_callback

        self.setWindowTitle(
            "Appointment Details"
        )

        self.resize(480, 440)

        layout = QVBoxLayout(self)

        layout.setContentsMargins(25, 25, 25, 25)

        layout.setSpacing(12)

        title = QLabel("Appointment")

        title.setObjectName("page_title")

        layout.addWidget(title)

        # ----------------------------------
        # Read-only facts
        # ----------------------------------

        facts = QFormLayout()

        facts.setHorizontalSpacing(20)

        facts.setVerticalSpacing(8)

        facts.addRow(
            "Patient",
            QLabel(
                f"{appointment.patient.first_name} "
                f"{appointment.patient.last_name}"
            )
        )

        facts.addRow(
            "Doctor",
            QLabel(
                f"Dr. {appointment.doctor.first_name} "
                f"{appointment.doctor.last_name}"
            )
        )

        facts.addRow(
            "Date",
            QLabel(
                appointment.appointment_date.strftime(
                    "%A, %d %B %Y  %H:%M"
                )
            )
        )

        facts.addRow(
            "Duration",
            QLabel(
                f"{appointment.duration_minutes} minutes"
            )
        )

        layout.addLayout(facts)

        # ----------------------------------
        # Editable
        # ----------------------------------

        layout.addWidget(QLabel("Visit type"))

        self.type_combo = QComboBox()
        self.type_combo.addItems(["Consultation", "Follow-up"])
        self.type_combo.setCurrentText(
            getattr(appointment, "appointment_type", None) or "Consultation"
        )
        self.type_combo.setEnabled(self.can_edit)
        layout.addWidget(self.type_combo)

        layout.addWidget(QLabel("Status"))

        self.status_combo = QComboBox()

        self.status_combo.addItems([
            "Scheduled",
            "Completed",
            "Cancelled",
            "No Show"
        ])

        self.status_combo.setCurrentText(
            appointment.status
        )

        self.status_combo.setEnabled(self.can_edit)

        layout.addWidget(
            self.status_combo
        )

        layout.addWidget(
            QLabel("Notes")
        )

        self.notes_edit = QTextEdit()

        self.notes_edit.setPlainText(
            appointment.notes or ""
        )

        self.notes_edit.setReadOnly(not self.can_edit)

        layout.addWidget(
            self.notes_edit
        )

        # ----------------------------------
        # Buttons
        # ----------------------------------

        buttons = QHBoxLayout()

        buttons.addStretch()

        close_btn = QPushButton("Close")

        close_btn.clicked.connect(self.close)

        buttons.addWidget(close_btn)

        if self.can_delete:

            delete_btn = QPushButton("Delete Appointment")

            delete_btn.clicked.connect(self.delete)

            buttons.addWidget(delete_btn)

        if self.can_edit:

            save_btn = QPushButton("Save Changes")

            save_btn.clicked.connect(self.save_changes)

            buttons.addWidget(save_btn)

        layout.addLayout(buttons)

    def save_changes(self):

        db = SessionLocal()

        try:

            updated = update_appointment(
                db=db,
                appointment_id=self.appointment.id,
                status=self.status_combo.currentText(),
                notes=self.notes_edit.toPlainText(),
                appointment_type=self.type_combo.currentText()
            )

            self.appointment = updated

            QMessageBox.information(
                self,
                "Success",
                "Appointment updated."
            )

            if self.refresh_callback:

                self.refresh_callback()

        except Exception as e:

            db.rollback()

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

            # Show the status that is really saved
            self.status_combo.setCurrentText(
                self.appointment.status
            )

        finally:

            db.close()

    def delete(self):

        reply = QMessageBox.question(
            self,
            "Delete",
            "Delete this appointment?"
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        db = SessionLocal()

        try:

            delete_appointment(
                db,
                self.appointment.id
            )

            QMessageBox.information(
                self,
                "Success",
                "Appointment deleted."
            )

            if self.refresh_callback:

                self.refresh_callback()

            self.close()

        except Exception as e:

            db.rollback()

            QMessageBox.critical(
                self,
                "Error",
                str(e)
            )

        finally:

            db.close()
