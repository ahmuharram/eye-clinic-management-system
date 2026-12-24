from pathlib import Path

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QHBoxLayout,
    QVBoxLayout,
)

from backend.database.db import SessionLocal
from backend.services import feedback_service

from frontend.windows.print_documents import open_file


class FeedbackDialog(QDialog):

    def __init__(self, parent=None):

        super().__init__(parent)

        self.setWindowTitle("Send Feedback")
        self.resize(520, 360)

        layout = QVBoxLayout(self)

        note = QLabel(
            "Write what you were doing and what went wrong. The program "
            "will create one file on the Desktop with this text, the "
            "program logs (passwords removed) and a check of the database. "
            "Send that file to the developer.")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.text = QPlainTextEdit()
        self.text.setPlaceholderText(
            "For example: I pressed Print and the window froze.")
        layout.addWidget(self.text, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)

        make = QPushButton("Create the File")
        make.clicked.connect(self.make)
        buttons.addWidget(make)

        layout.addLayout(buttons)

    def make(self):

        db = SessionLocal()

        try:
            description = self.text.toPlainText()
            path = feedback_service.make_bundle(db, description)
            link = feedback_service.whatsapp_url(description, path)
        except Exception as error:
            QMessageBox.warning(self, "Send Feedback", str(error))
            return
        finally:
            db.close()

        if link:
            QMessageBox.information(
                self, "Send Feedback",
                f"The file is ready:\n{path}\n\n"
                "WhatsApp will open now with a message to the developer, and "
                "the folder with the file. In WhatsApp press the paperclip, "
                "choose Document, pick the file and send.")
        else:
            QMessageBox.information(
                self, "Send Feedback",
                f"The file is ready:\n{path}\n\n"
                "The folder with the file will open now. Send the file to "
                "the person who looks after this program.")

        open_file(str(Path(path).parent))

        if link:
            QDesktopServices.openUrl(QUrl(link))

        self.accept()
