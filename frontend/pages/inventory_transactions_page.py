from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QComboBox,
    QPushButton,
    QMessageBox,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.services.inventory_transaction_service import (
    get_all_transactions
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.filter_bar import FilterBar
from frontend.widgets.theme import STOCK_TYPE_COLORS


TYPE_COLORS = STOCK_TYPE_COLORS


class InventoryTransactionsPage(QWidget):

    def __init__(self):
        super().__init__()

        # Plain-value copies of every movement; filtering happens here,
        # so typing in the search box never touches the database.
        self._rows = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        top_row = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by item, reference or type..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.apply_filter)
        top_row.addWidget(self.search_input, 1)

        self.type_combo = QComboBox()
        self.type_combo.addItem("All movements", None)
        self.type_combo.addItem("Stock In", "IN")
        self.type_combo.addItem("Stock Out", "OUT")
        self.type_combo.currentIndexChanged.connect(self.apply_filter)
        top_row.addWidget(self.type_combo)

        self.count_label = QLabel("")
        self.count_label.setObjectName("secondary_text")
        top_row.addWidget(self.count_label)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.load_transactions)
        top_row.addWidget(self.refresh_button)

        layout.addLayout(top_row)

        self.filter_bar = FilterBar()
        self.filter_bar.add_date_range("date", "Date")
        self.filter_bar.add_number_range(
            "quantity", "Quantity", maximum=1_000_000
        )
        self.filter_bar.changed.connect(self.apply_filter)
        layout.addWidget(self.filter_bar)

        self.table = DataTable(
            ["Date", "Type", "Item", "Quantity", "Reference"]
        )

        header = self.table.horizontalHeader()

        for column in (0, 1, 3):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )

        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)

        self.table.sort_by(0, ascending=False)

        layout.addWidget(self.table, 1)

        self.load_transactions()

    # --------------------------------------------------

    def load_transactions(self):

        db = SessionLocal()

        try:

            rows = []

            for tx in get_all_transactions(db):

                item = tx.item

                label = (
                    f"{item.item_code} - {item.item_name}"
                    if item else f"Item #{tx.inventory_item_id}"
                )

                rows.append(
                    {
                        "date": tx.created_at,
                        "type": tx.transaction_type or "",
                        "item": label,
                        "quantity": tx.quantity or 0,
                        "reference": tx.reference or ""
                    }
                )

            self._rows = rows

        except Exception as e:

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        self.apply_filter()

    def apply_filter(self):

        text = self.search_input.text().strip().lower()
        wanted_type = self.type_combo.currentData()

        shown = []

        for row in self._rows:

            if wanted_type and row["type"] != wanted_type:
                continue

            if not self.filter_bar.matches_date("date", row["date"]):
                continue

            if not self.filter_bar.matches_number(
                    "quantity", row["quantity"]):
                continue

            if text and text not in (
                f"{row['item']} {row['reference']} {row['type']}".lower()
            ):
                continue

            shown.append(row)

        table_rows = []

        for row in shown:

            created = row["date"]

            type_item = SortableItem(row["type"], row["type"])

            color = TYPE_COLORS.get(row["type"])

            if color:
                type_item.setBackground(QColor(color[0]))
                type_item.setForeground(QColor(color[1]))

            table_rows.append(
                [
                    SortableItem(
                        created.strftime("%d/%m/%Y  %H:%M")
                        if created else "",
                        created.timestamp() if created else 0
                    ),
                    type_item,
                    row["item"],
                    SortableItem(str(row["quantity"]), row["quantity"]),
                    row["reference"]
                ]
            )

        self.table.fill(table_rows)

        self.count_label.setText(f"{len(shown)} shown")
