from datetime import date

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QDateEdit,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.services import document_service
from backend.services.clinic_info_service import get_clinic_info
from backend.services.payment_service import get_cash_closing
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.theme import app_palette
from frontend.windows.print_documents import (
    ask_save_path,
    open_file,
    safe_file_name,
)


class CashClosingWindow(QWidget):

    """What came in on one day, by payment method and by cashier."""

    def __init__(self):
        super().__init__()

        self.data = None

        self.setPalette(app_palette())
        self.setWindowTitle("Daily Cash Closing")
        self.resize(820, 620)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)

        title = QLabel("Daily Cash Closing")
        title.setObjectName("page_title")
        layout.addWidget(title)

        top = QHBoxLayout()
        top.addWidget(QLabel("Day"))

        self.day = QDateEdit(QDate.currentDate())
        self.day.setCalendarPopup(True)
        self.day.setDisplayFormat("dd/MM/yyyy")
        self.day.setMaximumDate(QDate.currentDate())
        self.day.dateChanged.connect(self.reload)
        top.addWidget(self.day)

        today = QPushButton("Today")
        today.clicked.connect(lambda: self.day.setDate(QDate.currentDate()))
        top.addWidget(today)

        top.addStretch()

        self.pdf_button = QPushButton("Save as PDF")
        self.pdf_button.clicked.connect(self.save_pdf)
        top.addWidget(self.pdf_button)

        layout.addLayout(top)

        self.summary = QLabel("")
        font = self.summary.font()
        font.setBold(True)
        self.summary.setFont(font)
        layout.addWidget(self.summary)

        self.totals = QLabel("")
        self.totals.setObjectName("secondary_text")
        self.totals.setWordWrap(True)
        layout.addWidget(self.totals)

        self.table = DataTable(
            ["Time", "Receipt", "Invoice", "Method", "Amount", "Cashier"]
        )
        layout.addWidget(self.table, 1)

        close = QPushButton("Close")
        close.clicked.connect(self.close)
        layout.addWidget(close)

        self.reload()

    def reload(self):

        db = SessionLocal()

        try:
            self.data = get_cash_closing(db, self.day.date().toPyDate())
        except Exception as error:
            QMessageBox.warning(self, "Cash closing", str(error))
            return
        finally:
            db.close()

        d = self.data

        self.summary.setText(
            f"Received {d['received']:,.2f}   |   "
            f"Refunded {d['refunded']:,.2f}   |   "
            f"Net {d['net']:,.2f} EGP"
        )

        self.totals.setText(
            "By method:  " + (
                ",   ".join(f"{k} {v:,.2f}" for k, v in d["by_method"].items())
                or "-"
            )
            + "\n"
            + "By cashier:  " + (
                ",   ".join(f"{k} {v:,.2f}" for k, v in d["by_user"].items())
                or "-"
            )
        )

        self.table.fill([
            [p["time"], p["receipt"], p["invoice"], p["method"],
             SortableItem(f"{p['amount']:,.2f}", p["amount"]), p["by"]]
            for p in d["payments"]
        ])

    def save_pdf(self):

        if not self.data:
            return

        day = self.day.date().toPyDate()

        path = ask_save_path(
            self, safe_file_name(f"Cash closing {day:%Y-%m-%d}") + ".pdf"
        )

        if not path:
            return

        db = SessionLocal()

        try:
            document_service.cash_closing_pdf(
                get_clinic_info(db), self.data, path
            )
        except Exception as error:
            QMessageBox.warning(self, "Cash closing", str(error))
            return
        finally:
            db.close()

        open_file(path)
