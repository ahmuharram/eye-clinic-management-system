"""
WhatsApp reminders for a day's appointments: the window the Waiting Room
page opens, and the dialog that edits the message wording.
"""

from datetime import date

from PyQt6.QtCore import QDate, QUrl
from PyQt6.QtGui import QColor, QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from backend.database.db import SessionLocal
from backend.services import reminder_service

from frontend.widgets.data_table import DataTable


class _TextsDialog(QDialog):

    def __init__(self, texts, parent=None):

        super().__init__(parent)

        self.setWindowTitle("Reminder Messages")
        self.resize(560, 480)

        layout = QVBoxLayout(self)

        hint = QLabel(
            f"You can use {reminder_service.PLACEHOLDERS} in the messages. "
            f"They are replaced for every patient.")
        hint.setWordWrap(True)
        hint.setObjectName("secondary_text")
        layout.addWidget(hint)

        self.clinic = QLineEdit(texts["reminder_clinic"])
        self.appointment = QPlainTextEdit(texts["reminder_text"])

        layout.addWidget(QLabel("Clinic name"))
        layout.addWidget(self.clinic)
        layout.addWidget(QLabel("Appointment reminder"))
        layout.addWidget(self.appointment)

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)

        save = QPushButton("Save")
        save.clicked.connect(self.accept)
        buttons.addWidget(save)

        layout.addLayout(buttons)

    def values(self):

        return {
            "reminder_clinic": self.clinic.text(),
            "reminder_text": self.appointment.toPlainText(),
        }


class RemindersDialog(QDialog):

    def __init__(self, parent=None):

        super().__init__(parent)

        self.items = []

        self.setWindowTitle("WhatsApp Reminders")
        self.resize(980, 600)

        layout = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("Reminders for"))

        self.day_input = QDateEdit(QDate.currentDate().addDays(1))
        self.day_input.setCalendarPopup(True)
        self.day_input.setDisplayFormat("dd/MM/yyyy")
        self.day_input.dateChanged.connect(self.load)
        top.addWidget(self.day_input)

        self.hide_sent = QCheckBox("Hide the ones already sent")
        self.hide_sent.toggled.connect(self.load)
        top.addWidget(self.hide_sent)

        top.addStretch()

        self.texts_button = QPushButton("Edit Messages...")
        self.texts_button.clicked.connect(self.edit_texts)
        top.addWidget(self.texts_button)

        layout.addLayout(top)

        self.summary = QLabel("")
        self.summary.setObjectName("secondary_text")
        layout.addWidget(self.summary)

        self.table = DataTable([
            "Time", "Patient", "Type", "Phone", "WhatsApp", "Sent",
        ])
        self.table.setColumnWidth(1, 200)
        self.table.setColumnWidth(2, 220)
        self.table.itemSelectionChanged.connect(self._selected_changed)
        self.table.cellDoubleClicked.connect(lambda *_: self.open_whatsapp())
        layout.addWidget(self.table, 1)

        layout.addWidget(QLabel("Message (you can change it before sending)"))

        self.message = QPlainTextEdit()
        self.message.setFixedHeight(110)
        layout.addWidget(self.message)

        buttons = QHBoxLayout()

        self.open_button = QPushButton("Open WhatsApp")
        self.open_button.clicked.connect(self.open_whatsapp)
        buttons.addWidget(self.open_button)

        self.copy_button = QPushButton("Copy Message")
        self.copy_button.clicked.connect(self.copy_message)
        buttons.addWidget(self.copy_button)

        self.unmark_button = QPushButton("Mark as Not Sent")
        self.unmark_button.clicked.connect(self.unmark)
        buttons.addWidget(self.unmark_button)

        buttons.addStretch()

        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)

        layout.addLayout(buttons)

        self.load()

    def _day(self):

        picked = self.day_input.date()

        return date(picked.year(), picked.month(), picked.day())

    def load(self, *_):

        db = SessionLocal()

        try:
            items = reminder_service.reminders_for(db, self._day())
        except Exception as error:
            QMessageBox.warning(self, "WhatsApp Reminders", str(error))
            return
        finally:
            db.close()

        total = len(items)
        sent = sum(1 for i in items if i["sent"])
        no_number = sum(1 for i in items if not i["number"])

        if self.hide_sent.isChecked():
            items = [i for i in items if not i["sent"]]

        self.items = items

        self.table.fill([
            [i["time"] or "-", i["patient"],
             "Appointment" + (f"  {i['detail']}" if i["detail"] else ""),
             i["phone"] or "-",
             "Yes" if i["number"] else "No number",
             f"Sent by {i['sent_by']}" if i["sent"] else ""]
            for i in items
        ])

        for r, item in enumerate(items):
            colour = None

            if item["sent"]:
                colour = QColor("#dcfce7")
            elif not item["number"]:
                colour = QColor("#fee2e2")

            if colour:
                for c in range(self.table.columnCount()):
                    cell = self.table.item(r, c)
                    if cell:
                        cell.setBackground(colour)
                        cell.setForeground(QColor("#111827"))

        self.summary.setText(
            f"{total} reminder(s): {sent} sent, {total - sent - no_number} "
            f"still to send, {no_number} without a WhatsApp number.")

        self.message.clear()

    def _current(self):

        rows = {i.row() for i in self.table.selectedIndexes()}

        if len(rows) != 1:
            return None

        row = rows.pop()

        return self.items[row] if row < len(self.items) else None

    def _selected_changed(self):

        item = self._current()

        self.message.setPlainText(item["message"] if item else "")

    def open_whatsapp(self):

        item = self._current()

        if not item:
            QMessageBox.information(
                self, "WhatsApp Reminders", "Select a patient first.")
            return

        if not item["number"]:
            QMessageBox.warning(
                self, "WhatsApp Reminders",
                f"{item['patient']} has no mobile number WhatsApp can use "
                f"({item['phone'] or 'empty'}). Call the patient instead.")
            return

        text = self.message.toPlainText().strip() or item["message"]

        QDesktopServices.openUrl(QUrl(
            reminder_service.whatsapp_url(item["number"], text)))

        db = SessionLocal()

        try:
            reminder_service.mark_sent(
                db, item["kind"], item["ref_id"], item["day"])
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "WhatsApp Reminders", str(error))
        finally:
            db.close()

        row = self.table.currentRow()

        self.load()

        # move on to the next one still to send
        for r in range(row, len(self.items)):
            if not self.items[r]["sent"] and self.items[r]["number"]:
                self.table.selectRow(r)
                break

    def copy_message(self):

        from PyQt6.QtGui import QGuiApplication

        QGuiApplication.clipboard().setText(self.message.toPlainText())

    def unmark(self):

        item = self._current()

        if not item or not item["sent"]:
            return

        db = SessionLocal()

        try:
            reminder_service.unmark_sent(
                db, item["kind"], item["ref_id"], item["day"])
        finally:
            db.close()

        self.load()

    def edit_texts(self):

        db = SessionLocal()

        try:
            texts = reminder_service.get_templates(db)
        finally:
            db.close()

        dialog = _TextsDialog(texts, self)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        db = SessionLocal()

        try:
            reminder_service.save_templates(db, dialog.values())
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "WhatsApp Reminders", str(error))
            return
        finally:
            db.close()

        self.load()
