from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services import staff_attendance_service as staff
from backend.services.staff_attendance_service import StaffError

REFRESH_MS = 60_000


class StaffPage(QWidget):

    """Staff check themselves in and out on the shared reception PC."""

    def __init__(self):
        super().__init__()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel("Staff Attendance")
        title.setObjectName("page_title")
        layout.addWidget(title)

        bar = QHBoxLayout()

        self.employee = QComboBox()
        self.employee.setMinimumWidth(220)
        self.employee.currentIndexChanged.connect(self._employee_changed)
        bar.addWidget(self.employee)

        self.pin = QLineEdit()
        self.pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin.setPlaceholderText("PIN")
        self.pin.setMaximumWidth(120)
        self.pin.returnPressed.connect(lambda: self.punch("in"))
        bar.addWidget(self.pin)

        self.in_button = QPushButton("Check In")
        self.in_button.clicked.connect(lambda: self.punch("in"))
        bar.addWidget(self.in_button)

        self.out_button = QPushButton("Check Out")
        self.out_button.clicked.connect(lambda: self.punch("out"))
        bar.addWidget(self.out_button)

        bar.addStretch()

        self.pin_button = QPushButton("Set PIN...")
        self.pin_button.clicked.connect(self.set_pin)
        self.pin_button.setVisible(can("attendance.pins"))
        bar.addWidget(self.pin_button)

        layout.addLayout(bar)

        self.message = QLabel("")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)

        self.present_label = QLabel("")
        layout.addWidget(self.present_label)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(
            ["Name", "Check in", "Check out", "Time"])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(REFRESH_MS)

        self.refresh()

    def _employee_changed(self):

        has_pin = self.employee.currentData() or {}

        self.pin.setEnabled(bool(has_pin.get("has_pin")) if has_pin else False)

        if not self.pin.isEnabled():
            self.pin.clear()

    def refresh(self):

        db = SessionLocal()

        try:
            employees = staff.list_employees(db)
            log = staff.recent_log(db)
        except Exception as error:
            self.message.setText(str(error))
            return
        finally:
            db.close()

        current = (self.employee.currentData() or {}).get("id")

        self.employee.blockSignals(True)
        self.employee.clear()
        self.employee.addItem("— choose your name —", None)

        for e in employees:
            self.employee.addItem(e["name"], e)

        for i in range(self.employee.count()):
            data = self.employee.itemData(i)
            if data and data["id"] == current:
                self.employee.setCurrentIndex(i)

        self.employee.blockSignals(False)
        self._employee_changed()

        present = [r["name"] for r in log if r["present"]]
        self.present_label.setText(
            "In now: " + (", ".join(present) if present else "nobody"))

        self.table.setRowCount(len(log))

        for row, r in enumerate(log):
            values = [
                r["name"],
                f"{r['check_in']:%Y-%m-%d %H:%M}",
                f"{r['check_out']:%H:%M}" if r["check_out"] else "—",
                staff.minutes_text(r["minutes"]),
            ]

            for col, text in enumerate(values):
                item = QTableWidgetItem(text)

                if r["present"]:
                    item.setBackground(QColor("#dcfce7"))

                self.table.setItem(row, col, item)

        self.table.resizeColumnsToContents()

    def punch(self, action):

        data = self.employee.currentData()

        if not data:
            self.message.setText("Choose your name first.")
            return

        db = SessionLocal()

        try:
            text = staff.punch(db, data["id"], action, self.pin.text())
            self.message.setStyleSheet("color: #166534;")
            self.message.setText("✔ " + text)
            self.pin.clear()
        except StaffError as error:
            self.message.setStyleSheet("color: #b91c1c;")
            self.message.setText(str(error))
        except Exception as error:
            self.message.setStyleSheet("color: #b91c1c;")
            self.message.setText(str(error))
        finally:
            db.close()

        self.refresh()

    def set_pin(self):

        data = self.employee.currentData()

        if not data:
            QMessageBox.information(self, "PIN", "Choose a name first.")
            return

        pin, ok = QInputDialog.getText(
            self, "Set PIN",
            f"New PIN for {data['name']} (empty removes the PIN):",
            QLineEdit.EchoMode.Password)

        if not ok:
            return

        db = SessionLocal()

        try:
            staff.set_pin(db, data["id"], pin)
        except Exception as error:
            QMessageBox.warning(self, "PIN", str(error))
            return
        finally:
            db.close()

        self.refresh()
