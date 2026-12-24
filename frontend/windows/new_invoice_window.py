from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QComboBox,
    QCompleter,
    QPushButton,
    QMessageBox
)

from backend.database.db import SessionLocal

from backend.services.billing_service import (
    create_invoice,
    get_patient_visits_for_billing
)

from backend.services.patient_service import get_all_patients

from frontend.widgets.theme import light_palette


class NewInvoiceWindow(QWidget):

    """Create an invoice. The invoice number is generated automatically."""

    def __init__(self, on_created=None):

        """on_created: optional function called with the new invoice."""

        super().__init__()

        self.on_created = on_created

        self.setPalette(light_palette())

        self.setWindowTitle("New Invoice")

        self.resize(480, 300)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(8)

        title = QLabel("New Invoice")
        title.setObjectName("page_title")
        layout.addWidget(title)

        layout.addWidget(QLabel("Patient"))

        self.patient_combo = QComboBox()
        self.patient_combo.setEditable(True)
        self.patient_combo.setInsertPolicy(
            QComboBox.InsertPolicy.NoInsert
        )
        self.patient_combo.lineEdit().setPlaceholderText(
            "Type a name, phone or patient code..."
        )

        completer = self.patient_combo.completer()
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion
        )

        self.patient_combo.currentIndexChanged.connect(self.load_visits)
        self.patient_combo.activated.connect(self.load_visits)

        layout.addWidget(self.patient_combo)

        layout.addWidget(QLabel("Visit (optional)"))

        self.visit_combo = QComboBox()
        layout.addWidget(self.visit_combo)

        note = QLabel("The invoice number is generated automatically.")
        note.setObjectName("secondary_text")
        layout.addWidget(note)

        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.close)
        buttons.addWidget(cancel)

        self.create_button = QPushButton("Create Invoice")
        self.create_button.clicked.connect(self.create)
        buttons.addWidget(self.create_button)

        layout.addLayout(buttons)

        self.load_patients()

    # --------------------------------------------------

    def load_patients(self):

        db = SessionLocal()

        try:

            self.patient_combo.blockSignals(True)
            self.patient_combo.clear()

            for patient in get_all_patients(db):

                label = (
                    f"{patient.patient_code} - "
                    f"{patient.first_name} {patient.last_name}"
                )

                if patient.phone:
                    label += f" - {patient.phone}"

                self.patient_combo.addItem(label, patient.id)

            self.patient_combo.setCurrentIndex(-1)
            self.patient_combo.blockSignals(False)

        except Exception as e:

            QMessageBox.warning(self, "Patients", str(e))

        finally:

            db.close()

        self.load_visits()

    def selected_patient_id(self):

        index = self.patient_combo.findText(
            self.patient_combo.currentText(),
            Qt.MatchFlag.MatchFixedString
        )

        if index < 0:
            return None

        return self.patient_combo.itemData(index)

    def load_visits(self, *_):

        self.visit_combo.clear()
        self.visit_combo.addItem("No visit", None)

        patient_id = self.selected_patient_id()

        if not patient_id:
            return

        db = SessionLocal()

        try:

            for visit in get_patient_visits_for_billing(db, patient_id):

                date_text = (
                    visit.visit_date.strftime("%d/%m/%Y %H:%M")
                    if visit.visit_date else ""
                )

                self.visit_combo.addItem(
                    f"Visit #{visit.id} - {date_text}", visit.id
                )

        except Exception as e:

            QMessageBox.warning(self, "Visits", str(e))

        finally:

            db.close()

    def create(self):

        patient_id = self.selected_patient_id()

        if not patient_id:

            QMessageBox.warning(
                self,
                "Validation",
                "Please choose a patient from the list."
            )

            return

        db = SessionLocal()

        try:

            invoice = create_invoice(
                db, patient_id, self.visit_combo.currentData()
            )

            number = invoice.invoice_number

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        if self.on_created:
            self.on_created(number)

        self.close()