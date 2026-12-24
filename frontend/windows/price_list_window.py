from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from backend.services.service_price_service import (
    DEFAULT_CATEGORY,
    create_service_price,
    get_service_prices,
    update_service_price,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.theme import app_palette


class PriceListWindow(QWidget):

    """The clinic's fixed prices (consultations, scans...)."""

    def __init__(self, on_changed=None):
        super().__init__()

        self.on_changed = on_changed
        self.rows = {}
        self.selected_id = None
        self.can_manage = can("prices.manage")

        self.setPalette(app_palette())
        self.setWindowTitle("Price List")
        self.resize(760, 560)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)

        title = QLabel("Price List")
        title.setObjectName("page_title")
        layout.addWidget(title)

        hint = QLabel(
            "Services with fixed prices. On an invoice you pick one and "
            "can still change the price for that invoice."
        )
        hint.setObjectName("secondary_text")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.table = DataTable(["Name", "Category", "Price", "Status"])
        self.table.itemSelectionChanged.connect(self.on_select)
        layout.addWidget(self.table, 1)

        # ---------- form ----------
        form = QHBoxLayout()

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Service name")
        self.name_input.setMaxLength(150)
        form.addWidget(self.name_input, 3)

        self.category_input = QComboBox()
        self.category_input.setEditable(True)
        self.category_input.lineEdit().setPlaceholderText("Category")
        form.addWidget(self.category_input, 2)

        self.price_input = QLineEdit()
        self.price_input.setPlaceholderText("Price")
        self.price_input.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        form.addWidget(self.price_input, 1)

        layout.addLayout(form)

        buttons = QHBoxLayout()

        self.active_check = QCheckBox("Shown on invoices")
        self.active_check.setChecked(True)
        buttons.addWidget(self.active_check)

        buttons.addStretch()

        self.new_button = QPushButton("Clear")
        self.new_button.clicked.connect(self.clear_form)
        buttons.addWidget(self.new_button)

        self.add_button = QPushButton("Add New")
        self.add_button.clicked.connect(self.add_new)
        buttons.addWidget(self.add_button)

        self.save_button = QPushButton("Save Changes")
        self.save_button.clicked.connect(self.save_changes)
        buttons.addWidget(self.save_button)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        buttons.addWidget(close_button)

        layout.addLayout(buttons)

        for widget in (self.name_input, self.category_input, self.price_input,
                       self.active_check, self.add_button, self.save_button,
                       self.new_button):
            widget.setEnabled(self.can_manage)

        self.reload()
        self.clear_form()

    # ----------------------------------------------------------

    def reload(self):

        db = SessionLocal()

        try:
            prices = get_service_prices(db, include_inactive=True)
        except Exception as error:
            QMessageBox.warning(self, "Price List", str(error))
            return
        finally:
            db.close()

        self.rows = {p.id: p for p in prices}

        table_rows = []

        for p in prices:
            table_rows.append([
                p.name, p.category or "",
                (f"{float(p.price):,.2f}", float(p.price)),
                "Active" if p.is_active else "Hidden",
            ])

        self.table.fill(table_rows, ids=[p.id for p in prices])

        categories = sorted({p.category for p in prices if p.category}
                            | {DEFAULT_CATEGORY})

        current = self.category_input.currentText()
        self.category_input.clear()
        self.category_input.addItems(categories)
        self.category_input.setCurrentText(current)

    def on_select(self):

        row_id = self.table.selected_id()

        price = self.rows.get(row_id)

        if price is None:
            return

        self.selected_id = row_id
        self.name_input.setText(price.name)
        self.category_input.setCurrentText(price.category or "")
        self.price_input.setText(f"{float(price.price):.2f}")
        self.active_check.setChecked(bool(price.is_active))

    def clear_form(self):

        self.selected_id = None
        self.table.clearSelection()
        self.name_input.clear()
        self.category_input.setCurrentText("")
        self.price_input.clear()
        self.active_check.setChecked(True)
        self.name_input.setFocus()

    def _run(self, action):

        db = SessionLocal()

        try:
            action(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Price List", str(error))
            return False
        finally:
            db.close()

        self.reload()

        if self.on_changed:
            self.on_changed()

        return True

    def add_new(self):

        if self._run(lambda db: create_service_price(
                db, self.name_input.text(),
                self.category_input.currentText(),
                self.price_input.text())):
            self.clear_form()

    def save_changes(self):

        if self.selected_id is None:
            QMessageBox.information(
                self, "Price List", "Select a service from the list first.")
            return

        self._run(lambda db: update_service_price(
            db, self.selected_id, self.name_input.text(),
            self.category_input.currentText(), self.price_input.text(),
            self.active_check.isChecked()))
