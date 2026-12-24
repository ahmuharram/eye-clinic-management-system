from datetime import date

from PyQt6.QtCore import QDate, QSettings, Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QCompleter,
    QDateEdit,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services.visit_service import (
    create_visit,
    get_doctor_choices,
    get_known_medications,
)
from frontend.widgets.theme import app_palette

# Medicine table columns: (key, header)
ITEM_COLUMNS = [
    ("medication", "Medicine"),
    ("dose", "Dose"),
    ("frequency", "How often"),
    ("duration", "Duration"),
    ("notes", "Notes"),
]

# Quick fillers for the common ones
FREQUENCIES = [
    "Once daily", "Twice daily", "3 times daily", "4 times daily",
    "Every 2 hours", "Every 4 hours", "At bedtime", "When needed",
]


class SuggestDelegate(QStyledItemDelegate):

    """A cell that suggests words while typing (free text still allowed)."""

    def __init__(self, words, parent=None):
        super().__init__(parent)
        self.words = words

    def createEditor(self, parent, option, index):

        editor = QLineEdit(parent)

        completer = QCompleter(self.words, editor)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        editor.setCompleter(completer)

        return editor


class AddVisitWindow(QWidget):

    def __init__(self, patient, refresh_callback=None):
        super().__init__()

        self.patient = patient
        self.refresh_callback = refresh_callback
        self.saved_visit_id = None

        self.setPalette(app_palette())

        self.setWindowTitle(
            f"New Visit - {patient.first_name} {patient.last_name or ''}"
        )

        self.resize(860, 760)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 14)

        title = QLabel("New Visit")
        title.setObjectName("page_title")
        outer.addWidget(title)

        who = QLabel(
            f"Patient: {patient.first_name} {patient.last_name or ''}"
        )
        who.setObjectName("secondary_text")
        outer.addWidget(who)

        # Everything between the title and the buttons scrolls
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.setContentsMargins(0, 0, 8, 0)
        layout.setSpacing(8)

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # ---------- doctor and date ----------
        top = QHBoxLayout()
        top.addWidget(QLabel("Doctor"))

        self.doctor_combo = QComboBox()
        self.doctor_combo.addItem("- not specified -", None)
        top.addWidget(self.doctor_combo, 1)
        layout.addLayout(top)

        self._load_doctors()

        # ---------- history ----------
        self.complaint_input = self._add_field(layout, "Complaint", 60)
        self.history_input = self._add_field(
            layout, "History (diabetes, pressure, allergies, previous "
                    "surgery...)", 60
        )

        # ---------- eye examination ----------
        layout.addWidget(self._build_eye_group())

        self.examination_input = self._add_field(
            layout, "Examination findings", 60
        )
        self.diagnosis_input = self._add_field(layout, "Diagnosis", 60)
        self.treatment_input = self._add_field(layout, "Treatment", 60)

        # ---------- prescription ----------
        layout.addWidget(self._build_prescription_group())

        self.notes_input = self._add_field(layout, "Notes", 50)

        # ---------- follow-up ----------
        follow = QHBoxLayout()

        self.follow_check = QCheckBox("Follow-up visit on")
        self.follow_check.toggled.connect(
            lambda on: self.follow_date.setEnabled(on)
        )
        follow.addWidget(self.follow_check)

        self.follow_date = QDateEdit(QDate.currentDate().addDays(7))
        self.follow_date.setCalendarPopup(True)
        self.follow_date.setDisplayFormat("dd/MM/yyyy")
        self.follow_date.setMinimumDate(QDate.currentDate())
        self.follow_date.setEnabled(False)
        follow.addWidget(self.follow_date)

        for days, text in ((7, "1 week"), (14, "2 weeks"), (30, "1 month")):
            quick = QPushButton(text)
            quick.clicked.connect(
                lambda _=False, d=days: self._set_follow(d)
            )
            follow.addWidget(quick)

        follow.addStretch()
        layout.addLayout(follow)

        # ---------- buttons (always visible) ----------
        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel_button = QPushButton("Cancel")
        cancel_button.clicked.connect(self.close)
        buttons.addWidget(cancel_button)

        self.save_button = QPushButton("Save Visit")
        self.save_button.clicked.connect(self.save_visit)
        # The service also refuses; this just avoids a pointless click.
        self.save_button.setEnabled(can("visits.create"))
        buttons.addWidget(self.save_button)

        outer.addLayout(buttons)

        self.complaint_input.setFocus()

    # ----------------------------------------------------------

    @staticmethod
    def _add_field(layout, label, min_height):

        layout.addWidget(QLabel(label))

        field = QTextEdit()
        field.setAcceptRichText(False)
        field.setMinimumHeight(min_height)
        field.setMaximumHeight(min_height + 80)

        layout.addWidget(field)

        return field

    def _load_doctors(self):

        db = SessionLocal()

        try:
            for doctor_id, name in get_doctor_choices(db):
                self.doctor_combo.addItem(name, doctor_id)
        except Exception:
            pass
        finally:
            db.close()

        # the doctor chosen last time on this computer
        last = QSettings("EyeClinic", "Clinic").value("last_visit_doctor")

        try:
            index = self.doctor_combo.findData(int(last))
        except (TypeError, ValueError):
            index = -1

        if index >= 0:
            self.doctor_combo.setCurrentIndex(index)

    def _set_follow(self, days):

        self.follow_check.setChecked(True)
        self.follow_date.setDate(QDate.currentDate().addDays(days))

    def _build_eye_group(self):

        group = QGroupBox("Eye examination")

        grid = QGridLayout(group)

        grid.addWidget(QLabel(""), 0, 0)

        right = QLabel("Right eye (OD)")
        left = QLabel("Left eye (OS)")

        for label in (right, left):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)

        grid.addWidget(right, 0, 1)
        grid.addWidget(left, 0, 2)

        self.eye_inputs = {}

        rows = [
            ("Vision (unaided)", "va", "6/9, 6/60, CF..."),
            ("Best corrected vision", "bcva", "6/6"),
            ("Eye pressure (mmHg)", "iop", "15"),
            ("Refraction", "ref", "+1.00 / -0.50 x 90"),
        ]

        for row, (label, key, hint) in enumerate(rows, start=1):

            grid.addWidget(QLabel(label), row, 0)

            for column, side in ((1, "od"), (2, "os")):

                field = QLineEdit()
                field.setPlaceholderText(hint)
                field.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

                self.eye_inputs[f"{key}_{side}"] = field
                grid.addWidget(field, row, column)

        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(2, 1)

        return group

    def _build_prescription_group(self):

        group = QGroupBox("Prescription (medicines)")

        layout = QVBoxLayout(group)

        self.items_table = QTableWidget(0, len(ITEM_COLUMNS))
        self.items_table.setHorizontalHeaderLabels(
            [header for _, header in ITEM_COLUMNS]
        )
        self.items_table.verticalHeader().setVisible(False)
        self.items_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.items_table.setMinimumHeight(150)

        header = self.items_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        layout.addWidget(self.items_table)

        # names used before, offered while typing
        db = SessionLocal()

        try:
            self.known = get_known_medications(db)
        except Exception:
            self.known = []
        finally:
            db.close()

        self.items_table.setItemDelegateForColumn(
            0, SuggestDelegate(self.known, self.items_table)
        )
        self.items_table.setItemDelegateForColumn(
            2, SuggestDelegate(FREQUENCIES, self.items_table)
        )

        buttons = QHBoxLayout()

        add_button = QPushButton("Add medicine")
        add_button.clicked.connect(self.add_item_row)
        buttons.addWidget(add_button)

        remove_button = QPushButton("Remove selected")
        remove_button.clicked.connect(self.remove_item_row)
        buttons.addWidget(remove_button)

        buttons.addStretch()
        layout.addLayout(buttons)

        self.add_item_row()

        return group

    def add_item_row(self):

        row = self.items_table.rowCount()
        self.items_table.insertRow(row)

        for column in range(len(ITEM_COLUMNS)):
            self.items_table.setItem(row, column, QTableWidgetItem(""))

    def remove_item_row(self):

        row = self.items_table.currentRow()

        if row >= 0:
            self.items_table.removeRow(row)

    def _collect_items(self):

        items = []

        for row in range(self.items_table.rowCount()):

            item = {}

            for column, (key, _) in enumerate(ITEM_COLUMNS):
                cell = self.items_table.item(row, column)
                item[key] = cell.text().strip() if cell else ""

            if item["medication"]:
                items.append(item)

        return items

    # ----------------------------------------------------------

    def save_visit(self):

        # finish a cell that is still being edited
        self.items_table.setCurrentCell(-1, -1)

        complaint = self.complaint_input.toPlainText().strip()
        diagnosis = self.diagnosis_input.toPlainText().strip()
        treatment = self.treatment_input.toPlainText().strip()
        items = self._collect_items()

        if not (complaint or diagnosis or treatment or items):

            QMessageBox.warning(
                self,
                "Validation",
                "Please fill in at least the complaint, diagnosis, "
                "treatment or a medicine."
            )

            self.complaint_input.setFocus()

            return

        eye = {k: f.text().strip() for k, f in self.eye_inputs.items()}

        follow = (
            self.follow_date.date().toPyDate()
            if self.follow_check.isChecked() else None
        )

        doctor_id = self.doctor_combo.currentData()

        db = SessionLocal()

        try:

            visit = create_visit(
                db=db,
                patient_id=self.patient.id,
                complaint=complaint,
                diagnosis=diagnosis,
                treatment=treatment,
                notes=self.notes_input.toPlainText().strip(),
                doctor_id=doctor_id,
                follow_up_date=follow,
                iop_od=eye.pop("iop_od"),
                iop_os=eye.pop("iop_os"),
                history=self.history_input.toPlainText().strip(),
                examination=self.examination_input.toPlainText().strip(),
                prescription=items,
                **eye
            )

            self.saved_visit_id = visit.id

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        QSettings("EyeClinic", "Clinic").setValue(
            "last_visit_doctor", doctor_id or ""
        )

        if self.refresh_callback:
            self.refresh_callback()

        if items:

            answer = QMessageBox.question(
                self,
                "Visit saved",
                "Visit saved successfully.\n\nPrint the prescription now?",
            )

            if answer == QMessageBox.StandardButton.Yes:

                from frontend.windows.print_documents import print_document

                print_document(self, "prescription", self.saved_visit_id)

        else:

            QMessageBox.information(
                self, "Success", "Visit saved successfully."
            )

        self.close()
