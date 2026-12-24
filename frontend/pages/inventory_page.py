from datetime import date, timedelta

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QInputDialog,
    QMessageBox,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.inventory_service import (
    get_all_categories,
    get_all_items,
    search_items,
    get_item_by_code,
    stock_in,
    stock_out
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.filter_bar import FilterBar
from frontend.widgets.theme import LOW_STOCK, EXPIRED

from frontend.windows.add_inventory_item_window import (
    AddInventoryItemWindow
)

from frontend.windows.inventory_details_window import (
    InventoryDetailsWindow
)


LOW_STOCK_COLOR = LOW_STOCK
EXPIRED_COLOR = EXPIRED


class InventoryPage(QWidget):

    def __init__(self):
        super().__init__()

        self.details_window = None
        self.add_window = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        # ----------------------------------
        # Search / Actions
        # ----------------------------------

        top_row = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by item code, name, category or supplier..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.search)
        top_row.addWidget(self.search_input, 1)

        self.add_button = QPushButton("+ Add Item")
        self.add_button.clicked.connect(self.add_item)
        self.add_button.setVisible(can("inventory.create"))
        top_row.addWidget(self.add_button)

        self.stock_in_button = QPushButton("Stock In")
        self.stock_in_button.clicked.connect(self.stock_in_selected)
        self.stock_in_button.setVisible(can("inventory.stock_in"))
        top_row.addWidget(self.stock_in_button)

        self.stock_out_button = QPushButton("Stock Out")
        self.stock_out_button.clicked.connect(self.stock_out_selected)
        self.stock_out_button.setVisible(can("inventory.stock_out"))
        top_row.addWidget(self.stock_out_button)

        self.edit_button = QPushButton(
            "Edit" if can("inventory.edit") else "View"
        )
        self.edit_button.clicked.connect(self.edit_selected)
        top_row.addWidget(self.edit_button)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.refresh)
        top_row.addWidget(self.refresh_button)

        layout.addLayout(top_row)

        self.filter_bar = FilterBar()
        self.filter_bar.add_choice("category", "Category", [])
        self.filter_bar.add_choice(
            "stock", "Stock",
            [("Low stock", "low"), ("Out of stock", "out"),
             ("In stock", "in"), ("Expired", "expired"),
             ("Expiring within 60 days", "soon"), ("Has no price", "noprice")]
        )
        self.filter_bar.add_number_range(
            "price", "Selling price", maximum=10_000_000, decimals=2
        )
        self.filter_bar.changed.connect(self.search)
        layout.addWidget(self.filter_bar)

        # ----------------------------------
        # Table
        # ----------------------------------

        self.items_table = DataTable(
            [
                "Code",
                "Item",
                "Category",
                "Quantity",
                "Reorder",
                "Selling Price",
                "Expiry"
            ]
        )

        header = self.items_table.horizontalHeader()

        for column in (0, 2, 3, 4, 5, 6):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )

        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)

        self.items_table.sort_by(1)

        self.items_table.cellDoubleClicked.connect(self.open_item)

        layout.addWidget(self.items_table, 1)

        self.load_items()

    # ==================================================
    # LOAD / SEARCH
    # ==================================================

    def refresh(self):

        """Reload using whatever is typed in the search box."""

        self.search()

    def load_items(self):

        self._show(get_all_items)
        self._load_category_filter()

    def _load_category_filter(self):

        db = SessionLocal()

        try:
            self.filter_bar.set_choices(
                "category",
                [(c.name, c.id) for c in get_all_categories(db)]
            )
        except Exception:
            pass
        finally:
            db.close()

    def search(self):

        text = self.search_input.text().strip()

        if not text:

            self.load_items()

            return

        self._show(lambda db: search_items(db, text))

    def _show(self, getter):

        db = SessionLocal()

        try:

            self.populate_table(getter(db))

        except Exception as e:

            QMessageBox.critical(self, "Error", str(e))

        finally:

            db.close()

    # ==================================================
    # TABLE
    # ==================================================

    def populate_table(self, items):

        category = self.filter_bar.value("category")
        stock = self.filter_bar.value("stock")
        today = date.today()

        def keep(item):

            quantity = item.quantity or 0
            expiry = item.expiry_date
            price = float(item.selling_price or 0)

            if category is not None and item.category_id != category:
                return False

            if stock == "low" and quantity > (item.reorder_level or 0):
                return False

            if stock == "out" and quantity > 0:
                return False

            if stock == "in" and quantity <= 0:
                return False

            if stock == "expired" and not (expiry and expiry < today):
                return False

            if stock == "soon" and not (
                    expiry and today <= expiry <= today + timedelta(days=60)):
                return False

            if stock == "noprice" and price > 0:
                return False

            return self.filter_bar.matches_number("price", price)

        self._render_items([i for i in items if keep(i)])

    def _render_items(self, items):

        today = date.today()

        rows = []
        ids = []

        for item in items:

            quantity = item.quantity or 0
            reorder = item.reorder_level or 0

            quantity_item = SortableItem(str(quantity), quantity)

            if quantity <= reorder:
                quantity_item.setBackground(QColor(LOW_STOCK_COLOR[0]))
                quantity_item.setForeground(QColor(LOW_STOCK_COLOR[1]))

            expiry = item.expiry_date

            expiry_item = SortableItem(
                expiry.strftime("%d/%m/%Y") if expiry else "",
                expiry.toordinal() if expiry else 0
            )

            if expiry and expiry < today:
                expiry_item.setBackground(QColor(EXPIRED_COLOR[0]))
                expiry_item.setForeground(QColor(EXPIRED_COLOR[1]))

            price = item.selling_price or 0

            rows.append(
                [
                    item.item_code,
                    item.item_name,
                    item.category.name if item.category else "",
                    quantity_item,
                    SortableItem(str(reorder), reorder),
                    SortableItem(f"{price:.2f}", float(price)),
                    expiry_item
                ]
            )

            ids.append(item.id)

        self.items_table.fill(rows, ids)

    # ==================================================
    # ACTIONS
    # ==================================================

    def add_item(self):

        self.add_window = AddInventoryItemWindow(self.refresh)

        self.add_window.show()

    def _selected_item_id(self):

        item_id = self.items_table.selected_id()

        if item_id is None:

            QMessageBox.warning(
                self,
                "No Item Selected",
                "Please select an item first."
            )

        return item_id

    def stock_in_selected(self):

        self._change_stock(stock_in, "Stock In", "Quantity to add:")

    def stock_out_selected(self):

        self._change_stock(stock_out, "Stock Out", "Quantity to remove:")

    def _change_stock(self, action, title, prompt):

        item_id = self._selected_item_id()

        if item_id is None:
            return

        quantity, ok = QInputDialog.getInt(
            self, title, prompt, 1, 1, 1_000_000
        )

        if not ok:
            return

        db = SessionLocal()

        try:

            action(db, item_id, quantity)

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, title, str(e))

            return

        finally:

            db.close()

        self.refresh()

        self._select_item_id(item_id)

    def _select_item_id(self, item_id):

        """Keep the same item selected after the table is reloaded."""

        for row in range(self.items_table.rowCount()):

            cell = self.items_table.item(row, 0)

            if cell and cell.data(Qt.ItemDataRole.UserRole) == item_id:

                self.items_table.selectRow(row)

                return

    def edit_selected(self):

        code = self.items_table.selected_text(0)

        if not code:

            QMessageBox.warning(
                self,
                "No Item Selected",
                "Please select an item first."
            )

            return

        self.open_by_code(code)

    def open_item(self, row, column):

        cell = self.items_table.item(row, 0)

        if cell:
            self.open_by_code(cell.text())

    def open_by_code(self, item_code):

        db = SessionLocal()

        try:

            inventory_item = get_item_by_code(db, item_code)

            if not inventory_item:

                QMessageBox.warning(
                    self, "Error", "Inventory item not found."
                )

                return

            self.details_window = InventoryDetailsWindow(
                inventory_item,
                self.refresh
            )

            self.details_window.show()

        finally:

            db.close()
