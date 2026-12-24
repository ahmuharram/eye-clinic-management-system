import os
import tempfile
import uuid

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services.file_service import (
    ALLOWED,
    KINDS,
    add_file,
    delete_file,
    get_file,
    list_files,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.theme import app_palette

EYE_TEXT = {"R": "Right eye", "L": "Left eye", "B": "Both eyes"}


def _size_text(size):

    if size < 1024 * 1024:
        return f"{max(1, size // 1024)} KB"

    return f"{size / 1024 / 1024:.1f} MB"


class _UploadDialog(QDialog):

    def __init__(self, parent, count):
        super().__init__(parent)

        self.setWindowTitle("Add Files")
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel(f"{count} file(s) selected."))

        form = QFormLayout()

        self.kind = QComboBox()

        for kind in KINDS:
            self.kind.addItem(kind, kind)

        form.addRow("Type", self.kind)

        self.eye = QComboBox()
        self.eye.addItem("-", None)

        for code, text in EYE_TEXT.items():
            self.eye.addItem(text, code)

        form.addRow("Eye", self.eye)

        self.note = QLineEdit()
        form.addRow("Note", self.note)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class PatientFilesWindow(QWidget):

    """ID cards, X-rays, lab results and photos of one patient."""

    def __init__(self, patient, on_changed=None):
        super().__init__()

        self.patient = patient
        self.on_changed = on_changed

        self.setPalette(app_palette())
        self.setWindowTitle(
            f"Files - {patient.first_name} {patient.last_name or ''}"
        )
        self.resize(860, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel(
            f"{patient.first_name} {patient.last_name or ''}  "
            f"({patient.patient_code})"
        )
        title.setObjectName("page_title")
        layout.addWidget(title)

        self.table = DataTable(
            ["Date", "Type", "Eye", "File", "Size", "Note", "Added By"]
        )
        self.table.itemDoubleClicked.connect(lambda _i: self.open_file())
        layout.addWidget(self.table, 1)

        row = QHBoxLayout()

        upload = QPushButton("＋ Add Files...")
        upload.clicked.connect(self.upload)
        upload.setVisible(can("files.upload"))
        row.addWidget(upload)

        open_button = QPushButton("Open")
        open_button.clicked.connect(self.open_file)
        row.addWidget(open_button)

        save = QPushButton("Save a Copy...")
        save.clicked.connect(self.save_copy)
        row.addWidget(save)

        delete = QPushButton("Delete")
        delete.clicked.connect(self.remove)
        delete.setVisible(can("files.delete"))
        row.addWidget(delete)

        row.addStretch()

        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)

        layout.addLayout(row)

        self.reload()

    def _changed(self):

        self.reload()

        if self.on_changed:
            self.on_changed()

    def reload(self):

        db = SessionLocal()

        try:
            files = list_files(db, self.patient.id)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Files", str(error))
            return
        finally:
            db.close()

        self.table.fill(
            [
                [
                    SortableItem(
                        f"{f['uploaded_at'].astimezone():%d/%m/%Y %H:%M}"
                        if f["uploaded_at"] else "",
                        f["uploaded_at"].timestamp()
                        if f["uploaded_at"] else 0),
                    f["kind"], EYE_TEXT.get(f["eye"], ""), f["filename"],
                    SortableItem(_size_text(f["size"]), f["size"]),
                    f["note"], f["uploaded_by"],
                ]
                for f in files
            ],
            ids=[f["id"] for f in files],
        )

    def upload(self):

        extensions = " ".join(f"*.{e}" for e in sorted(ALLOWED))

        paths, _filter = QFileDialog.getOpenFileNames(
            self, "Choose files", "",
            f"Pictures and PDF ({extensions});;All files (*)"
        )

        if not paths:
            return

        dialog = _UploadDialog(self, len(paths))

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        problems = []
        added = 0

        for path in paths:

            try:
                with open(path, "rb") as handle:
                    raw = handle.read()
            except OSError as error:
                problems.append(f"{os.path.basename(path)}: {error}")
                continue

            db = SessionLocal()

            try:
                add_file(
                    db, self.patient.id, os.path.basename(path), raw,
                    dialog.kind.currentData(), dialog.eye.currentData(),
                    dialog.note.text())
                added += 1
            except Exception as error:
                db.rollback()
                problems.append(str(error))
            finally:
                db.close()

        if problems:
            QMessageBox.warning(
                self, "Files",
                f"{added} file(s) added.\n\n" + "\n".join(problems)
            )

        self._changed()

    def _selected(self):

        file_id = self.table.selected_id()

        if file_id is None:
            QMessageBox.information(
                self, "Files", "Please select a file first."
            )

        return file_id

    def _fetch(self, file_id):

        db = SessionLocal()

        try:
            return get_file(db, file_id)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Files", str(error))
            return None
        finally:
            db.close()

    def open_file(self):

        file_id = self._selected()

        if file_id is None:
            return

        fetched = self._fetch(file_id)

        if not fetched:
            return

        name, _mime, data = fetched

        # a private temporary copy, with a name that cannot clash
        folder = os.path.join(tempfile.gettempdir(), "EyeClinic_files")
        os.makedirs(folder, exist_ok=True)

        path = os.path.join(
            folder, f"{uuid.uuid4().hex[:8]}_{os.path.basename(name)}")

        with open(path, "wb") as handle:
            handle.write(data)

        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def save_copy(self):

        file_id = self._selected()

        if file_id is None:
            return

        fetched = self._fetch(file_id)

        if not fetched:
            return

        name, _mime, data = fetched

        path, _filter = QFileDialog.getSaveFileName(self, "Save a copy", name)

        if not path:
            return

        try:
            with open(path, "wb") as handle:
                handle.write(data)
        except OSError as error:
            QMessageBox.warning(self, "Files", str(error))

    def remove(self):

        file_id = self._selected()

        if file_id is None:
            return

        if QMessageBox.question(
            self, "Files", "Delete this file for good?"
        ) != QMessageBox.StandardButton.Yes:
            return

        db = SessionLocal()

        try:
            delete_file(db, file_id)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Files", str(error))
            return
        finally:
            db.close()

        self._changed()
