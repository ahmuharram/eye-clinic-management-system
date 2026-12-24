"""
Printing of visit documents: asks for what the document needs, saves the
PDF where the user chooses and opens it (so it can be printed from the
PDF viewer).
"""

import re
from datetime import date

from PyQt6.QtCore import QDate, QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTextEdit,
)

from backend.database.db import SessionLocal
from backend.services import document_service
from backend.services.clinic_info_service import get_clinic_info
from backend.services.visit_service import get_visit_print_data

DOCUMENTS = {
    # key: (menu text, file name start)
    "prescription": ("Prescription", "Prescription"),
    "report": ("Medical report", "Medical report"),
    "sick_leave": ("Sick leave certificate", "Sick leave"),
    "referral": ("Referral letter", "Referral"),
}


class _ExtraDialog(QDialog):

    """The few questions a sick-leave certificate or referral needs."""

    def __init__(self, parent, kind):
        super().__init__(parent)

        self.kind = kind

        self.setWindowTitle(DOCUMENTS[kind][0])
        self.setMinimumWidth(460)

        form = QFormLayout(self)

        if kind == "sick_leave":

            self.days = QSpinBox()
            self.days.setRange(1, 60)
            self.days.setValue(3)
            form.addRow("Number of days", self.days)

            self.start = QDateEdit(QDate.currentDate())
            self.start.setCalendarPopup(True)
            self.start.setDisplayFormat("dd/MM/yyyy")
            form.addRow("From", self.start)

            self.with_diagnosis = QCheckBox("Print the diagnosis")
            form.addRow("", self.with_diagnosis)

        else:

            self.to = QLineEdit()
            self.to.setPlaceholderText("Doctor or hospital")
            form.addRow("Refer to", self.to)

            self.specialty = QLineEdit()
            form.addRow("Specialty", self.specialty)

            self.reason = QTextEdit()
            self.reason.setAcceptRichText(False)
            self.reason.setFixedHeight(80)
            form.addRow("Reason", self.reason)

        self.notes = QTextEdit()
        self.notes.setAcceptRichText(False)
        self.notes.setFixedHeight(60)
        form.addRow("Notes", self.notes)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def values(self):

        notes = self.notes.toPlainText().strip()

        if self.kind == "sick_leave":
            return {
                "days": self.days.value(),
                "from_date": self.start.date().toPyDate(),
                "include_diagnosis": self.with_diagnosis.isChecked(),
                "notes": notes,
            }

        return {
            "to": self.to.text().strip(),
            "specialty": self.specialty.text().strip(),
            "reason": self.reason.toPlainText().strip(),
            "notes": notes,
        }


def safe_file_name(text):

    """Letters, digits, spaces and . _ - only."""

    return re.sub(r"[^\w .\-]", "", text, flags=re.UNICODE).strip() or "document"


def ask_save_path(parent, default_name):

    path, _ = QFileDialog.getSaveFileName(
        parent, "Save document", default_name, "PDF files (*.pdf)"
    )

    if path and not path.lower().endswith(".pdf"):
        path += ".pdf"

    return path


def open_file(path):

    QDesktopServices.openUrl(QUrl.fromLocalFile(path))


def print_document(parent, kind, visit_id):

    """Make the PDF of one visit document and open it."""

    extra = None

    if kind in ("sick_leave", "referral"):

        dialog = _ExtraDialog(parent, kind)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        extra = dialog.values()

    db = SessionLocal()

    try:
        data = get_visit_print_data(db, visit_id)
        info = get_clinic_info(db)
    except Exception as error:
        QMessageBox.warning(parent, "Print", str(error))
        return
    finally:
        db.close()

    default_name = safe_file_name(
        f"{DOCUMENTS[kind][1]} {data['patient']['code']} "
        f"{date.today():%Y-%m-%d}"
    ) + ".pdf"

    path = ask_save_path(parent, default_name)

    if not path:
        return

    try:

        if kind == "prescription":
            document_service.prescription_pdf(info, data, path)
        elif kind == "report":
            document_service.medical_report_pdf(info, data, path)
        elif kind == "sick_leave":
            document_service.sick_leave_pdf(info, data, path, extra)
        else:
            document_service.referral_pdf(info, data, path, extra)

    except PermissionError:
        QMessageBox.warning(
            parent, "Print",
            "The file could not be saved. If it is open in a PDF viewer, "
            "close it and try again."
        )
        return

    except Exception as error:
        QMessageBox.warning(parent, "Print", f"Could not make the PDF:\n{error}")
        return

    open_file(path)
