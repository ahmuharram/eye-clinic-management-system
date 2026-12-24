from decimal import Decimal

from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QTableWidget,
    QTableWidgetItem
)

from backend.database.db import SessionLocal
from backend.services.report_service import (
    get_daily_revenue,
    get_daily_total
)


class DailyRevenueWindow(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowTitle(
            "Daily Revenue Report"
        )

        self.resize(800, 600)

        layout = QVBoxLayout()
        self.setLayout(layout)

        self.total_label = QLabel()

        layout.addWidget(self.total_label)

        self.table = QTableWidget()

        self.table.setColumnCount(4)

        self.table.setHorizontalHeaderLabels(
            [
                "Invoice",
                "Patient Name",
                "Amount",
                "Status"
            ]
        )

        layout.addWidget(self.table)

        self.load_data()

    def load_data(self):

        db = SessionLocal()

        try:

            invoices = get_daily_revenue(db)

            self.table.setRowCount(
                len(invoices)
            )

            for row, invoice in enumerate(invoices):

                self.table.setItem(
                    row,
                    0,
                    QTableWidgetItem(
                        invoice.invoice_number
                    )
                )

                self.table.setItem(
                    row,
                    1,
                    QTableWidgetItem(
                        f"{invoice.patient.first_name} "
                        f"{invoice.patient.last_name}"
                    )
                )

                self.table.setItem(
                    row,
                    2,
                    QTableWidgetItem(
                        f"{invoice.total_amount}"
                    )
                )

                self.table.setItem(
                    row,
                    3,
                    QTableWidgetItem(
                        invoice.payment_status
                    )
                )

            total = get_daily_total(db)

            if total is None:
                total = Decimal("0.00")

            self.total_label.setText(
                f"Today's Revenue: {total} EGP"
            )

        finally:
            db.close()