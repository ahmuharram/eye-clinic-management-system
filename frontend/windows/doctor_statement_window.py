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
from backend.services.doctor_finance_service import doctor_statement
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.stat_card import StatCard
from frontend.widgets.theme import app_palette
from frontend.windows.print_documents import (
    ask_save_path,
    open_file,
    safe_file_name,
)


class DoctorStatementWindow(QWidget):

    """What one doctor earned between two dates, and what they were paid."""

    def __init__(self, doctor_id, doctor_name):
        super().__init__()

        self.doctor_id = doctor_id
        self.doctor_name = doctor_name
        self.data = None

        self.setPalette(app_palette())
        self.setWindowTitle(f"Statement - {doctor_name}")
        self.resize(980, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel(doctor_name)
        title.setObjectName("page_title")
        layout.addWidget(title)

        bar = QHBoxLayout()

        today = QDate.currentDate()

        bar.addWidget(QLabel("From"))
        self.from_date = QDateEdit(QDate(today.year(), today.month(), 1))
        self.from_date.setCalendarPopup(True)
        self.from_date.dateChanged.connect(self.reload)
        bar.addWidget(self.from_date)

        bar.addWidget(QLabel("To"))
        self.to_date = QDateEdit(today)
        self.to_date.setCalendarPopup(True)
        self.to_date.dateChanged.connect(self.reload)
        bar.addWidget(self.to_date)

        bar.addStretch()

        pdf = QPushButton("Save as PDF")
        pdf.clicked.connect(self.save_pdf)
        bar.addWidget(pdf)

        layout.addLayout(bar)

        cards = QHBoxLayout()

        self.cards = {}

        for key, label, icon in (
            ("period_earned", "Earned in period", "💼"),
            ("period_paid", "Paid in period", "💵"),
            ("balance", "Balance owed (all time)", "⚖"),
        ):
            card = StatCard(label, "0.00", icon)
            self.cards[key] = card
            cards.addWidget(card)

        layout.addLayout(cards)

        self.table = DataTable(
            ["Date", "Invoice", "Patient", "Service", "Eye", "Price",
             "Materials", "Basis", "Collected", "Share"]
        )
        layout.addWidget(self.table, 1)

        self.extra = QLabel("")
        self.extra.setWordWrap(True)
        self.extra.setObjectName("secondary_text")
        layout.addWidget(self.extra)

        close_row = QHBoxLayout()
        close_row.addStretch()
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        close_row.addWidget(close)
        layout.addLayout(close_row)

        self.reload()

    def _range(self):

        return (self.from_date.date().toPyDate(),
                self.to_date.date().toPyDate())

    def reload(self, *_):

        d1, d2 = self._range()

        if d1 > d2:
            return

        db = SessionLocal()

        try:
            self.data = doctor_statement(db, self.doctor_id, d1, d2)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Statement", str(error))
            return
        finally:
            db.close()

        data = self.data

        for key in ("period_earned", "period_paid", "balance"):
            self.cards[key].set_value(f"{data[key]:,.2f}")

        self.table.fill([
            [
                f"{r['date']:%d/%m/%Y}" if r["date"] else "",
                r["invoice"], r["patient"], r["service"], r["eye"],
                SortableItem(f"{r['price']:,.2f}", float(r["price"])),
                SortableItem(f"{r['consumables']:,.2f}",
                             float(r["consumables"])),
                r["how"],
                SortableItem(f"{r['collected'] * 100:.0f}%",
                             float(r["collected"])),
                SortableItem(f"{r['earned']:,.2f}", float(r["earned"])),
            ]
            for r in data["lines"]
        ])

        parts = []

        if data["adjustments"]:
            parts.append(
                "Adjustments: " + ", ".join(
                    f"{a['note']} {a['amount']:+,.2f}"
                    for a in data["adjustments"]
                )
            )

        if data["payouts"]:
            parts.append(
                "Paid: " + ", ".join(
                    f"{p['date']:%d/%m} {p['amount']:,.2f}"
                    for p in data["payouts"]
                )
            )

        self.extra.setText("     ".join(parts))

    def save_pdf(self):

        if not self.data:
            return

        d1, d2 = self._range()

        path = ask_save_path(
            self,
            safe_file_name(f"Statement {self.doctor_name} {d1:%Y-%m-%d}")
            + ".pdf"
        )

        if not path:
            return

        db = SessionLocal()

        try:
            document_service.doctor_statement_pdf(
                get_clinic_info(db), self.data, path
            )
        except Exception as error:
            QMessageBox.warning(self, "Statement", str(error))
            return
        finally:
            db.close()

        open_file(path)
