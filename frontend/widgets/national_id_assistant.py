"""
Helps while a national ID is typed (Add Patient and Patient Details):

  * a valid 14-digit Egyptian ID fills the date of birth and gender,
    but only when those are still empty (or were filled by the ID);
  * Arabic digits are turned into 0-9 as they are typed;
  * if the ID already belongs to another patient, a notice appears with
    a button that opens that patient.

Put  assistant.panel  in the layout below the national ID field.
"""

import logging

from PyQt6.QtCore import QObject, Qt, QTimer
from PyQt6.QtWidgets import (
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget
)

from backend.database.db import SessionLocal
from backend.services.patient_service import (
    find_patient_by_national_id,
    normalize_national_id,
    parse_national_id
)

from frontend.widgets.theme import WARNING

logger = logging.getLogger(__name__)

MIN_LENGTH = 7


class NationalIdAssistant(QObject):

    def __init__(
            self,
            id_input,
            dob_input,
            gender_combo,
            exclude_id=None,
            open_patient=None
    ):
        super().__init__(id_input)

        self.id_input = id_input
        self.dob_input = dob_input
        self.gender_combo = gender_combo
        self.exclude_id = exclude_id
        self.open_patient = open_patient

        self._auto_dob = None
        self._auto_gender = None
        self._existing_code = None

        # ---------- widgets ----------

        self.panel = QWidget()

        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(0, 2, 0, 0)
        layout.setSpacing(4)

        self.hint = QLabel("")
        self.hint.setObjectName("secondary_text")
        self.hint.setVisible(False)
        layout.addWidget(self.hint)

        self.banner = QWidget()
        self.banner.setVisible(False)
        self.banner.setObjectName("nid_banner")
        self.banner.setStyleSheet(
            f"#nid_banner {{ background: {WARNING[0]}; "
            f"border-radius: 6px; }}"
        )

        row = QVBoxLayout(self.banner)
        row.setContentsMargins(10, 6, 10, 8)
        row.setSpacing(6)

        self.banner_text = QLabel("")
        self.banner_text.setWordWrap(True)
        self.banner_text.setStyleSheet(
            f"background: transparent; color: {WARNING[1]};"
        )
        row.addWidget(self.banner_text)

        self.open_button = QPushButton("Open Patient")
        self.open_button.clicked.connect(self._open)
        row.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(self.banner)

        # ---------- behaviour ----------

        # textEdited: only when the USER types, so opening an existing
        # patient never changes anything.
        id_input.textEdited.connect(self._edited)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self.check_duplicate)

    # ------------------------------------------------------

    def _edited(self, text):

        number = normalize_national_id(text)

        if number != text.strip():
            self.id_input.setText(number)

        self._autofill(number)

        self._timer.start()

    def _autofill(self, number):

        decoded = parse_national_id(number)

        filled = False

        if decoded:

            dob = self.dob_input.value()

            if dob is None or dob == self._auto_dob:
                self.dob_input.set_value(decoded["date_of_birth"])
                self._auto_dob = decoded["date_of_birth"]
                filled = True

            if self.gender_combo.currentText() in ("", self._auto_gender):
                index = self.gender_combo.findText(decoded["gender"])

                if index >= 0:
                    self.gender_combo.setCurrentIndex(index)
                    self._auto_gender = decoded["gender"]
                    filled = True

        self.hint.setText("Filled from the national ID")
        self.hint.setVisible(filled)

    def check_duplicate(self):

        number = normalize_national_id(self.id_input.text())

        self._existing_code = None
        self.banner.setVisible(False)

        if len(number) < MIN_LENGTH:
            return

        db = SessionLocal()

        try:
            existing = find_patient_by_national_id(
                db, number, self.exclude_id
            )

            if existing:

                name = (
                    f"{existing.first_name} {existing.last_name or ''}"
                ).strip()

                self._existing_code = existing.patient_code

                self.banner_text.setText(
                    f"This national ID already belongs to "
                    f"{name} ({existing.patient_code})."
                )

                self.banner.setVisible(True)

        except Exception:
            logger.exception("National ID check failed")

        finally:
            db.close()

    def _open(self):

        if self._existing_code and self.open_patient:
            self.open_patient(self._existing_code)
