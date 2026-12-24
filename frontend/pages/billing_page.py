from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QComboBox,
    QPushButton,
    QLabel,
    QMessageBox,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.billing_service import (
    get_all_invoices,
    search_invoices,
    get_invoice_by_number
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.filter_bar import FilterBar

from frontend.windows.cash_closing_window import CashClosingWindow
from frontend.windows.new_invoice_window import NewInvoiceWindow
from frontend.windows.price_list_window import PriceListWindow

from frontend.widgets.theme import PAYMENT_COLORS

from frontend.windows.invoice_details_window import (
    InvoiceDetailsWindow
)


STATUS_COLORS = PAYMENT_COLORS


class BillingPage(QWidget):

    def __init__(self):
        super().__init__()

        self.new_window = None
        self.invoice_window = None
        self.price_window = None
        self.cash_window = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        top_row = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by invoice number, patient or status..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.load_invoices)
        top_row.addWidget(self.search_input, 1)

        self.status_combo = QComboBox()
        self.status_combo.addItem("All invoices", None)
        self.status_combo.addItem("Unpaid", "Unpaid")
        self.status_combo.addItem("Partial", "Partial")
        self.status_combo.addItem("Paid", "Paid")
        self.status_combo.currentIndexChanged.connect(self.load_invoices)
        top_row.addWidget(self.status_combo)

        self.count_label = QLabel("")
        self.count_label.setObjectName("secondary_text")
        top_row.addWidget(self.count_label)

        self.add_button = QPushButton("+ New Invoice")
        self.add_button.clicked.connect(self.new_invoice)
        self.add_button.setVisible(can("billing.create"))
        top_row.addWidget(self.add_button)

        self.open_button = QPushButton("Open")
        self.open_button.clicked.connect(self.open_selected)
        top_row.addWidget(self.open_button)

        self.prices_button = QPushButton("Price List")
        self.prices_button.clicked.connect(self.open_price_list)
        self.prices_button.setVisible(can("prices.manage"))
        top_row.addWidget(self.prices_button)

        self.cash_button = QPushButton("Daily Cash")
        self.cash_button.clicked.connect(self.open_cash_closing)
        self.cash_button.setVisible(can("cash.close"))
        top_row.addWidget(self.cash_button)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.load_invoices)
        top_row.addWidget(self.refresh_button)

        layout.addLayout(top_row)

        self.filter_bar = FilterBar()
        self.filter_bar.add_date_range("date", "Date")
        self.filter_bar.add_number_range(
            "total", "Total", maximum=100_000_000, decimals=2
        )
        self.filter_bar.changed.connect(self.load_invoices)
        layout.addWidget(self.filter_bar)

        self.invoices_table = DataTable(
            ["Invoice", "Patient", "Date", "Status", "Total", "Paid",
             "Balance"]
        )

        header = self.invoices_table.horizontalHeader()

        for column in (0, 2, 3, 4, 5, 6):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )

        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)

        self.invoices_table.sort_by(0, ascending=False)

        self.invoices_table.cellDoubleClicked.connect(
            lambda row, column: self.open_selected()
        )

        layout.addWidget(self.invoices_table, 1)

        self.load_invoices()

    # ==================================================

    def load_invoices(self):

        text = self.search_input.text().strip()
        wanted_status = self.status_combo.currentData()

        db = SessionLocal()

        try:

            invoices = (
                search_invoices(db, text) if text
                else get_all_invoices(db)
            )

            rows = []

            for invoice in invoices:

                if wanted_status and invoice.payment_status != wanted_status:
                    continue

                total_value = float(invoice.total_amount or 0)

                if not self.filter_bar.matches_date(
                        "date", invoice.created_at):
                    continue

                if not self.filter_bar.matches_number(
                        "total", total_value):
                    continue

                patient = invoice.patient

                name = (
                    f"{patient.first_name} {patient.last_name}"
                    if patient else ""
                )

                created = invoice.created_at

                status_item = SortableItem(
                    invoice.payment_status or "",
                    invoice.payment_status or ""
                )

                colors = STATUS_COLORS.get(invoice.payment_status)

                if colors:
                    status_item.setBackground(QColor(colors[0]))
                    status_item.setForeground(QColor(colors[1]))

                total = invoice.total_amount or 0
                paid = invoice.paid_amount or 0

                rows.append(
                    [
                        invoice.invoice_number,
                        name,
                        SortableItem(
                            created.strftime("%d/%m/%Y")
                            if created else "",
                            created.timestamp() if created else 0
                        ),
                        status_item,
                        SortableItem(f"{total:.2f}", float(total)),
                        SortableItem(f"{paid:.2f}", float(paid)),
                        SortableItem(
                            f"{total - paid:.2f}", float(total - paid)
                        ),
                    ]
                )

            self.invoices_table.fill(rows)

            self.count_label.setText(f"{len(rows)} shown")

        except Exception as e:

            QMessageBox.critical(self, "Error", str(e))

        finally:

            db.close()

    def new_invoice(self):

        self.new_window = NewInvoiceWindow(self.invoice_created)

        self.new_window.show()

    def invoice_created(self, invoice_number):

        self.load_invoices()

        # Open the new invoice straight away so items can be added.
        self.open_by_number(invoice_number)

    def open_price_list(self):

        self.price_window = PriceListWindow()
        self.price_window.show()

    def open_cash_closing(self):

        self.cash_window = CashClosingWindow()
        self.cash_window.show()

    def open_selected(self):

        number = self.invoices_table.selected_text(0)

        if not number:

            QMessageBox.warning(
                self,
                "No Invoice Selected",
                "Please select an invoice first."
            )

            return

        self.open_by_number(number)

    def open_by_number(self, invoice_number):

        db = SessionLocal()

        try:

            invoice = get_invoice_by_number(db, invoice_number)

            if not invoice:

                QMessageBox.warning(
                    self, "Error", "Invoice not found."
                )

                return

            self.invoice_window = InvoiceDetailsWindow(
                invoice,
                self.load_invoices
            )

            self.invoice_window.show()

        finally:

            db.close()
