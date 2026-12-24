from datetime import date

from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QMessageBox,
    QSpinBox,
    QVBoxLayout,
)

from backend.database.db import SessionLocal
from backend.services import document_service
from backend.services.clinic_info_service import get_clinic_info
from frontend.windows.print_documents import (
    ask_save_path,
    open_file,
    safe_file_name,
)


class LabelDialog(QDialog):

    """How many barcode labels, and on what kind of paper."""

    def __init__(self, parent, patient):
        super().__init__(parent)

        self.patient = patient
        self.settings = QSettings("EyeClinic", "EyeClinic")

        self.setWindowTitle("Print Labels")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(
            f"{patient.first_name} {patient.last_name or ''}  "
            f"({patient.patient_code})"
        ))

        form = QFormLayout()

        self.copies = QSpinBox()
        self.copies.setRange(1, 100)
        self.copies.setValue(1)
        form.addRow("Copies", self.copies)

        self.paper = QComboBox()

        for key, (text, _w, _h) in document_service.LABEL_SIZES.items():
            self.paper.addItem(text, key)

        saved = self.settings.value("labels/paper", "label_printer")
        self.paper.setCurrentIndex(max(0, self.paper.findData(saved)))

        form.addRow("Paper", self.paper)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(
            "Make PDF")
        buttons.accepted.connect(self.make)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def make(self):

        mode = self.paper.currentData()

        self.settings.setValue("labels/paper", mode)

        patient = self.patient

        label = {
            "name": f"{patient.first_name} {patient.last_name or ''}".strip(),
            "code": patient.patient_code,
            "doctor": "",
            "date": f"{date.today():%d/%m/%Y}",
        }

        path = ask_save_path(
            self, safe_file_name(f"Label {patient.patient_code}") + ".pdf"
        )

        if not path:
            return

        db = SessionLocal()

        try:
            document_service.patient_labels_pdf(
                get_clinic_info(db), [label] * self.copies.value(), path,
                mode)
        except Exception as error:
            QMessageBox.warning(self, "Labels", str(error))
            return
        finally:
            db.close()

        open_file(path)

        self.accept()
