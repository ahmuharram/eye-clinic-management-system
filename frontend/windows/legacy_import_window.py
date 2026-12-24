"""Import the old system's history (eye_center.db)."""

import threading

from PyQt6.QtCore import QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from backend.database.db import SessionLocal
from backend.services import legacy_import_service as service

from frontend.widgets.data_table import DataTable

COUNT_LABELS = (
    ("patients_new", "New patients"),
    ("patients_matched", "Patients already in the system (same national ID)"),
    ("patients_before", "Patients imported before"),
    ("doctors_new", "New doctors"),
    ("doctors_matched", "Doctors already in the system"),
    ("prices_new", "New prices in the price list"),
    ("contracts_new", "New contracts"),
    ("visits_new", "New visits with invoices"),
    ("visits_without_lines", "  of them without any procedure line"),
    ("visits_before", "Visits imported before"),
    ("payments_new", "New payments"),
)


class _Worker(QThread):

    progress = pyqtSignal(str)
    done = pyqtSignal(object, str)

    def __init__(self, path, parts, commit, cancel):
        super().__init__()
        self.path, self.parts, self.commit = path, parts, commit
        self.cancel = cancel

    def run(self):

        db = SessionLocal()

        try:
            result = service.run_import(
                db, self.path, self.parts, commit=self.commit,
                progress=self.progress.emit, cancel=self.cancel.is_set)
            self.done.emit(result, "")

        except Exception as error:
            db.rollback()
            self.done.emit(None, str(error) or type(error).__name__)

        finally:
            db.close()


class LegacyImportWindow(QDialog):

    def __init__(self, parent=None):

        super().__init__(parent)

        self.setWindowTitle("Import the Old System")
        self.resize(900, 700)

        self._cancel = threading.Event()
        self._workers = []
        self._previewed = None          # (path, parts) of the last good preview

        layout = QVBoxLayout(self)

        note = QLabel(
            "Choose the old program's database file (eye_center.db). It is "
            "only read, never changed. First press Preview: the program does "
            "the whole import and then undoes it, so you see exactly what "
            "would happen. Then press Import. Importing the same file twice "
            "does not add anything twice.")
        note.setWordWrap(True)
        layout.addWidget(note)

        row = QHBoxLayout()

        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("eye_center.db")
        self.path_edit.textChanged.connect(self._changed)
        row.addWidget(self.path_edit, 1)

        browse = QPushButton("Choose File...")
        browse.clicked.connect(self.browse)
        row.addWidget(browse)

        layout.addLayout(row)

        self.file_info = QLabel("")
        self.file_info.setWordWrap(True)
        layout.addWidget(self.file_info)

        box = QGroupBox("What to import")
        box_layout = QVBoxLayout(box)

        self.checks = {}

        for key in service.PARTS:
            check = QCheckBox(service.PART_NAMES[key])
            check.setChecked(True)
            check.toggled.connect(self._changed)
            self.checks[key] = check
            box_layout.addWidget(check)

        layout.addWidget(box)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.counts = DataTable(["What", "How many"])
        self.counts.setColumnWidth(0, 520)
        layout.addWidget(self.counts, 1)

        layout.addWidget(QLabel("Problems and things to check"))

        self.issues = DataTable(["Kind", "Record", "What happened"])
        self.issues.setColumnWidth(1, 220)
        self.issues.setColumnWidth(2, 460)
        layout.addWidget(self.issues, 1)

        buttons = QHBoxLayout()

        self.preview_button = QPushButton("Preview")
        self.preview_button.clicked.connect(lambda: self.start(False))
        buttons.addWidget(self.preview_button)

        self.import_button = QPushButton("Import")
        self.import_button.clicked.connect(self.confirm_import)
        buttons.addWidget(self.import_button)

        self.stop_button = QPushButton("Stop")
        self.stop_button.clicked.connect(self._cancel.set)
        buttons.addWidget(self.stop_button)

        buttons.addStretch()

        close = QPushButton("Close")
        close.clicked.connect(self.close)
        buttons.addWidget(close)

        layout.addLayout(buttons)

        self._busy(False)

    # ---- state

    def _parts(self):

        return [k for k, check in self.checks.items() if check.isChecked()]

    def _busy(self, busy):

        self._is_busy = busy

        has_file = bool(self.path_edit.text().strip())

        self.preview_button.setEnabled(not busy and has_file)
        self.import_button.setEnabled(
            not busy and self._previewed == (self.path_edit.text().strip(),
                                             tuple(self._parts())))
        self.stop_button.setVisible(busy)
        self.path_edit.setEnabled(not busy)

        for check in self.checks.values():
            check.setEnabled(not busy)

    def _changed(self, *_):

        # a new file or other ticks need a new preview
        self._busy(self._is_busy)

    # ---- choosing the file

    def browse(self):

        path, _ = QFileDialog.getOpenFileName(
            self, "Old database", "", "Database (*.db *.sqlite);;All files (*)")

        if not path:
            return

        self.path_edit.setText(path)

        try:
            info = service.inspect_file(path)
        except Exception as error:
            self.file_info.setText(str(error))
            return

        c = info["counts"]

        text = (
            f"Found {c['patients']} patients, {c['cases']} visits, "
            f"{c['procedures']} procedures, {c['payments']} payments.")

        if info["left_out"]:
            text += "\nNot imported by this tool: " + ", ".join(
                f"{label} ({count})" for label, count in info["left_out"])

        self.file_info.setText(text)

    # ---- running

    def start(self, commit):

        path = self.path_edit.text().strip()
        parts = self._parts()

        if not parts:
            QMessageBox.information(
                self, "Import", "Tick at least one thing to import.")
            return

        self._cancel.clear()
        self._busy(True)
        self.status.setText("Working...")

        worker = _Worker(path, parts, commit, self._cancel)
        worker.progress.connect(self.status.setText)
        worker.done.connect(lambda r, e: self._finished(r, e, commit, path, parts))

        self._workers.append(worker)

        def forget(worker=worker):
            if worker in self._workers:
                self._workers.remove(worker)

        worker.finished.connect(forget)
        worker.start()

    def _finished(self, result, error, commit, path, parts):

        self._busy(False)

        if error:
            self.status.setText(error)
            QMessageBox.warning(
                self, "Import",
                error + ("\n\nNothing was saved." if commit else ""))
            return

        self._show(result)

        if commit:
            self._previewed = None
            self._busy(False)
            self.status.setText(
                "Imported. The old data is now in the program. Importing the "
                "same file again will not add anything twice.")
            QMessageBox.information(
                self, "Import",
                "The old data was imported.\n\nNext: check a few patients and "
                "invoices against the old program, "
                "and set the doctors' percentages again.")
            return

        self._previewed = (path, tuple(result["parts"]))
        self._busy(False)

        problems = len(result["issues"])

        self.status.setText(
            "Preview done, nothing was saved. "
            + (f"{problems} record(s) need a look (below). " if problems else "")
            + "If it looks right, press Import.")

    def _show(self, result):

        counts = result["counts"]

        rows = [[label, f"{counts[key]:,}"]
                for key, label in COUNT_LABELS if counts.get(key)]

        if result.get("invoice_total"):
            rows.append(["Total of the imported invoices (EGP)",
                         f"{result['invoice_total']:,.2f}"])

        self.counts.fill(rows or [["Nothing new to import", ""]])

        self.issues.fill([
            [i["kind"], i["ref"], i["text"]] for i in result["issues"]])

    def confirm_import(self):

        answer = QMessageBox.question(
            self, "Import",
            "Import the old data now?\n\nMake a backup of the database "
            "first if you have not. This cannot be undone from here.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)

        if answer == QMessageBox.StandardButton.Yes:
            self.start(True)

    def closeEvent(self, event):

        self._cancel.set()

        for worker in list(self._workers):
            worker.wait(5000)

        super().closeEvent(event)
