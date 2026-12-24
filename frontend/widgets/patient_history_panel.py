from datetime import datetime

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QVBoxLayout
)

from backend.database.db import SessionLocal

from backend.services.patient_history_service import (
    get_patient_history,
    get_patient_summary
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.theme import (
    PATIENT_TYPE_COLORS,
    PAYMENT_COLORS,
    STATUS_COLORS
)


def format_when(when):

    if not when or when == datetime.min:
        return ""

    if when.hour or when.minute:
        return when.strftime("%d/%m/%Y %H:%M")

    return when.strftime("%d/%m/%Y")


class PatientHistoryPanel(QGroupBox):

    """
    What a patient has done at the clinic: a summary line and a
    timeline of visits, appointments and invoices.
    """

    def __init__(self):
        super().__init__("Patient History")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 22, 14, 12)
        layout.setSpacing(8)

        summary = QHBoxLayout()
        summary.setSpacing(24)

        self.type_label = QLabel("")
        self.visits_label = QLabel("")
        self.last_label = QLabel("")

        for label in (
            self.type_label,
            self.visits_label,
            self.last_label
        ):
            label.setObjectName("secondary_text")
            summary.addWidget(label)

        summary.addStretch()
        layout.addLayout(summary)

        self.table = DataTable(
            ["Date", "Type", "Summary", "Details", "Status"]
        )
        self.table.setMinimumHeight(90)
        layout.addWidget(self.table, 1)

        self.empty_label = QLabel("Select a patient to see the history.")
        self.empty_label.setObjectName("secondary_text")
        layout.addWidget(self.empty_label)

        self.clear()

    def clear(self):

        for label in (
            self.type_label,
            self.visits_label,
            self.last_label
        ):
            label.setText("")

        self.table.fill([], [])
        self.table.setVisible(False)
        self.empty_label.setText("Select a patient to see the history.")
        self.empty_label.setVisible(True)

    def show_patient(self, patient_id):

        if patient_id is None:
            self.clear()
            return

        db = SessionLocal()

        try:

            summary = get_patient_summary(db, patient_id)
            events = get_patient_history(db, patient_id)

        except Exception as e:

            QMessageBox.warning(self, "Load Error", str(e))

            return

        finally:

            db.close()

        last = summary["last_visit"]

        self.type_label.setText(f"Type: {summary['type']}")
        self.visits_label.setText(
            f"Consultations: {summary['consultations']}"
        )
        self.last_label.setText(
            f"Last visit: {format_when(last) or '-'}"
        )

        rows = []

        for event in events:

            when = event["date"]

            status_item = SortableItem(event["status"], event["status"])

            colors = (
                STATUS_COLORS.get(event["status"])
                or PAYMENT_COLORS.get(event["status"])
            )

            if colors:
                status_item.setBackground(QColor(colors[0]))
                status_item.setForeground(QColor(colors[1]))

            details = SortableItem(event["details"], event["details"])
            details.setToolTip(event["details"])

            rows.append(
                [
                    SortableItem(format_when(when), when.timestamp()
                                 if when != datetime.min else 0),
                    event["kind"],
                    event["title"],
                    details,
                    status_item
                ]
            )

        self.table.fill(rows, [None] * len(rows))
        self.table.sort_by(0, ascending=False)

        has_rows = bool(rows)

        self.table.setVisible(has_rows)
        self.empty_label.setText("No history yet.")
        self.empty_label.setVisible(not has_rows)

    def type_color(self, patient_type):

        return PATIENT_TYPE_COLORS.get(patient_type)