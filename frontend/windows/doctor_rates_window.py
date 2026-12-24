from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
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
from backend.services.doctor_finance_service import (
    delete_package,
    get_rates,
    list_packages,
    set_package,
    set_rates,
)
from backend.services.doctor_service import get_active_doctors
from backend.services.service_price_service import get_service_prices
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.theme import app_palette


class PackageDialog(QDialog):

    """One package: for an operation, how much the centre keeps."""

    def __init__(self, parent, doctors, services):
        super().__init__(parent)

        self.setWindowTitle("Package")
        self.setMinimumWidth(420)

        self.values = None

        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.service_combo = QComboBox()

        for service_id, name in services:
            self.service_combo.addItem(name, service_id)

        form.addRow("Operation *", self.service_combo)

        self.doctor_combo = QComboBox()
        self.doctor_combo.addItem("Any doctor", None)

        for doctor_id, name in doctors:
            self.doctor_combo.addItem(name, doctor_id)

        form.addRow("Doctor", self.doctor_combo)

        self.fee_input = QLineEdit()
        self.fee_input.setPlaceholderText("Amount the centre keeps")
        form.addRow("Centre keeps *", self.fee_input)

        layout.addLayout(form)

        note = QLabel(
            "The doctor gets: price - this amount - materials used. "
            "A package for a named doctor wins over \"Any doctor\"."
        )
        note.setWordWrap(True)
        note.setObjectName("secondary_text")
        layout.addWidget(note)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept(self):

        if self.service_combo.currentData() is None:
            QMessageBox.warning(self, "Package", "Choose an operation.")
            return

        self.values = (
            self.doctor_combo.currentData(),
            self.service_combo.currentData(),
            self.fee_input.text(),
        )

        self.accept()


class DoctorRatesWindow(QWidget):

    """Percentages per doctor and the operation packages."""

    def __init__(self):
        super().__init__()

        self.setPalette(app_palette())
        self.setWindowTitle("Doctor Percentages and Packages")
        self.resize(760, 640)

        self.editable = can("doctors.rates")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel("Doctor Percentages")
        title.setObjectName("page_title")
        layout.addWidget(title)

        form = QFormLayout()

        self.doctor_combo = QComboBox()
        self.doctor_combo.currentIndexChanged.connect(self._load_rates)
        form.addRow("Doctor", self.doctor_combo)

        self.operation_input = QLineEdit()
        self.operation_input.setPlaceholderText("0 - 100")
        form.addRow("Operations %", self.operation_input)

        self.exam_input = QLineEdit()
        self.exam_input.setPlaceholderText("0 - 100")
        form.addRow("Exams %", self.exam_input)

        layout.addLayout(form)

        save_row = QHBoxLayout()
        self.save_button = QPushButton("Save Percentages")
        self.save_button.clicked.connect(self.save_rates)
        save_row.addWidget(self.save_button)
        save_row.addStretch()
        layout.addLayout(save_row)

        note = QLabel(
            "Changing a percentage affects new invoice lines only. "
            "Lines already given to a doctor keep the percentage they had."
        )
        note.setWordWrap(True)
        note.setObjectName("secondary_text")
        layout.addWidget(note)

        packages_title = QLabel("Operation Packages")
        packages_title.setObjectName("page_title")
        layout.addWidget(packages_title)

        self.table = DataTable(["Operation", "Doctor", "Centre keeps"])
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()

        self.add_button = QPushButton("Add / Change Package")
        self.add_button.clicked.connect(self.add_package)
        buttons.addWidget(self.add_button)

        self.delete_button = QPushButton("Delete Package")
        self.delete_button.clicked.connect(self.remove_package)
        buttons.addWidget(self.delete_button)

        buttons.addStretch()

        close = QPushButton("Close")
        close.clicked.connect(self.close)
        buttons.addWidget(close)

        layout.addLayout(buttons)

        for widget in (self.operation_input, self.exam_input,
                       self.save_button, self.add_button,
                       self.delete_button):
            widget.setEnabled(self.editable)

        self._load_doctors()
        self._load_packages()

    def _load_doctors(self):

        db = SessionLocal()

        try:
            self.doctors = [
                (d.id, f"Dr. {d.first_name} {d.last_name}")
                for d in get_active_doctors(db)
            ]
        finally:
            db.close()

        self.doctor_combo.blockSignals(True)
        self.doctor_combo.clear()

        for doctor_id, name in self.doctors:
            self.doctor_combo.addItem(name, doctor_id)

        self.doctor_combo.blockSignals(False)

        self._load_rates()

    def _load_rates(self, *_):

        doctor_id = self.doctor_combo.currentData()

        if doctor_id is None:
            self.operation_input.clear()
            self.exam_input.clear()
            return

        db = SessionLocal()

        try:
            operation, exam = get_rates(db, doctor_id)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Percentages", str(error))
            return
        finally:
            db.close()

        self.operation_input.setText(f"{operation:.2f}")
        self.exam_input.setText(f"{exam:.2f}")

    def save_rates(self):

        doctor_id = self.doctor_combo.currentData()

        if doctor_id is None:
            return

        db = SessionLocal()

        try:
            set_rates(
                db, doctor_id,
                self.operation_input.text(), self.exam_input.text()
            )
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Percentages", str(error))
            return
        finally:
            db.close()

        QMessageBox.information(self, "Percentages", "Saved.")

    def _load_packages(self):

        db = SessionLocal()

        try:
            packages = list_packages(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Packages", str(error))
            return
        finally:
            db.close()

        self.table.fill(
            [
                [p["service"], p["doctor"],
                 SortableItem(f"{p['fee']:,.2f}", float(p["fee"]))]
                for p in packages
            ],
            ids=[p["id"] for p in packages],
        )

    def add_package(self):

        db = SessionLocal()

        try:
            services = [
                (s.id, s.name) for s in get_service_prices(db)
                if getattr(s, "is_active", True)
            ]
        finally:
            db.close()

        dialog = PackageDialog(self, self.doctors, services)

        if dialog.exec() != PackageDialog.DialogCode.Accepted:
            return

        doctor_id, service_id, fee = dialog.values

        db = SessionLocal()

        try:
            set_package(db, doctor_id, service_id, fee)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Package", str(error))
            return
        finally:
            db.close()

        self._load_packages()

    def remove_package(self):

        package_id = self.table.selected_id()

        if package_id is None:
            QMessageBox.information(
                self, "Package", "Please select a package first."
            )
            return

        db = SessionLocal()

        try:
            delete_package(db, package_id)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Package", str(error))
            return
        finally:
            db.close()

        self._load_packages()
