from decimal import Decimal, InvalidOperation

from datetime import date, timedelta

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLineEdit,
    QPushButton,
    QComboBox,
    QGroupBox,
    QInputDialog,
    QMessageBox,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.inventory_service import (
    stock_in,
    stock_out,
    write_off_batch,
    update_item,
    get_item_by_code,
    get_item_by_id,
    get_all_categories,
    get_item_transactions
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.supplier_picker import SupplierPicker
from frontend.widgets.theme import app_palette, EXPIRED, WARNING
from frontend.windows.stock_in_dialog import StockInDialog
from backend.services.batch_service import get_item_batches


class InventoryDetailsWindow(QWidget):

    def __init__(self, item, on_changed=None):

        """
        item:       the inventory item to show
        on_changed: optional function called after the item or its
                    stock changes (the page uses it to reload)
        """

        super().__init__()

        self.item = item
        self.on_changed = on_changed

        self.can_edit = can("inventory.edit")
        self.can_stock_in = can("inventory.stock_in")
        self.can_stock_out = can("inventory.stock_out")

        self.setPalette(app_palette())

        self.setWindowTitle(item.item_name)

        self.resize(860, 760)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel(item.item_name)
        title.setObjectName("page_title")
        layout.addWidget(title)

        # ----------------------------------
        # Details
        # ----------------------------------

        details = QGroupBox("Item Details")

        form = QGridLayout(details)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        form.addWidget(QLabel("Item Code"), 0, 0)
        # The code can be changed: stock history and invoices point to the
        # item itself, not to its code.
        self.code_input = QLineEdit(item.item_code)
        self.code_input.setMaxLength(50)
        form.addWidget(self.code_input, 0, 1)

        form.addWidget(QLabel("Current Stock"), 0, 2)
        self.stock_label = QLabel()
        form.addWidget(self.stock_label, 0, 3)

        form.addWidget(QLabel("Item Name *"), 1, 0)
        self.name_input = QLineEdit()
        form.addWidget(self.name_input, 1, 1)

        form.addWidget(QLabel("Category"), 1, 2)
        self.category_combo = QComboBox()
        form.addWidget(self.category_combo, 1, 3)

        form.addWidget(QLabel("Supplier"), 2, 0)
        self.supplier_picker = SupplierPicker()
        form.addWidget(self.supplier_picker, 2, 1)

        form.addWidget(QLabel("Reorder Level"), 2, 2)
        self.reorder_input = QLineEdit()
        form.addWidget(self.reorder_input, 2, 3)

        form.addWidget(QLabel("Purchase Price"), 3, 0)
        self.purchase_input = QLineEdit()
        form.addWidget(self.purchase_input, 3, 1)

        form.addWidget(QLabel("Selling Price"), 3, 2)
        self.selling_input = QLineEdit()
        form.addWidget(self.selling_input, 3, 3)

        form.addWidget(QLabel("Nearest Expiry"), 4, 0)

        # Each delivery has its own expiry date: see the batch list below.
        self.expiry_label = QLabel()
        form.addWidget(self.expiry_label, 4, 1)

        layout.addWidget(details)

        # ----------------------------------
        # Buttons
        # ----------------------------------

        buttons = QHBoxLayout()

        self.stock_in_button = QPushButton("Stock In")
        self.stock_in_button.clicked.connect(self.add_stock)
        self.stock_in_button.setVisible(self.can_stock_in)
        buttons.addWidget(self.stock_in_button)

        self.stock_out_button = QPushButton("Stock Out")
        self.stock_out_button.clicked.connect(self.remove_stock)
        self.stock_out_button.setVisible(self.can_stock_out)
        buttons.addWidget(self.stock_out_button)

        buttons.addStretch()

        self.save_button = QPushButton("Save Changes")
        self.save_button.clicked.connect(self.save_changes)
        self.save_button.setVisible(self.can_edit)
        buttons.addWidget(self.save_button)

        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.close_button)

        layout.addLayout(buttons)

        # ----------------------------------
        # Batches
        # ----------------------------------

        batches_title = QLabel("Batches in Stock (used soonest expiry first)")
        batches_title.setObjectName("secondary_text")
        layout.addWidget(batches_title)

        self.batches_table = DataTable(
            ["Lot", "Brand", "Supplier", "Expires", "Received", "Left",
             "Cost", "Received on"]
        )

        self.batches_table.setMinimumHeight(150)
        layout.addWidget(self.batches_table, 1)

        self.write_off_button = QPushButton("Write Off Selected Batch")
        self.write_off_button.clicked.connect(self.write_off)
        self.write_off_button.setVisible(self.can_stock_out)
        layout.addWidget(self.write_off_button)

        # ----------------------------------
        # Stock history
        # ----------------------------------

        history_title = QLabel("Stock History")
        history_title.setObjectName("secondary_text")
        layout.addWidget(history_title)

        self.transactions_table = DataTable(
            ["Date", "Type", "Quantity", "Reference"]
        )

        self.transactions_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )

        layout.addWidget(self.transactions_table, 1)

        # Without edit rights the fields are for reading only.
        if not self.can_edit:

            self.supplier_picker.set_read_only(True)

            for field in (
                    self.code_input,
                    self.name_input,
                    self.reorder_input,
                    self.purchase_input,
                    self.selling_input
            ):
                field.setReadOnly(True)

            self.category_combo.setEnabled(False)

        self.load_categories()
        self.fill_form()
        self.refresh()

    # ==================================================
    # LOAD
    # ==================================================

    def load_categories(self):

        db = SessionLocal()

        try:

            self.category_combo.clear()
            self.category_combo.addItem("No category", None)

            for category in get_all_categories(db):
                self.category_combo.addItem(category.name, category.id)

        finally:

            db.close()

    def fill_form(self):

        item = self.item

        self.stock_label.setText(str(item.quantity or 0))

        self.name_input.setText(item.item_name or "")
        self.supplier_picker.set_supplier(
            item.supplier_id, legacy_name=item.supplier or ""
        )
        self.reorder_input.setText(str(item.reorder_level or 0))
        self.purchase_input.setText(f"{item.purchase_price or 0:.2f}")
        self.selling_input.setText(f"{item.selling_price or 0:.2f}")

        index = self.category_combo.findData(item.category_id)
        self.category_combo.setCurrentIndex(max(index, 0))

        self._show_expiry()

    def _show_expiry(self):

        expiry = self.item.expiry_date

        if not expiry:
            self.expiry_label.setText("No expiry date")
            return

        text = f"{expiry:%d/%m/%Y}"

        if expiry < date.today():
            text += "   (EXPIRED stock - write it off)"

        self.expiry_label.setText(text)

    def reload_item(self):

        """Fetch the latest values of this item from the database."""

        db = SessionLocal()

        try:

            fresh = get_item_by_id(db, self.item.id)

            if fresh:
                self.item = fresh

        finally:

            db.close()

    def refresh(self):

        self.stock_label.setText(str(self.item.quantity or 0))
        self._show_expiry()

        db = SessionLocal()

        try:

            self._load_batches(db)

            transactions = get_item_transactions(db, self.item.id)

            rows = []

            for trx in transactions:

                created = trx.created_at

                rows.append(
                    [
                        (
                            created.strftime("%d/%m/%Y  %H:%M")
                            if created else "",
                            created.timestamp() if created else 0
                        ),
                        trx.transaction_type,
                        (str(trx.quantity), trx.quantity or 0),
                        getattr(trx, "reference", "") or ""
                    ]
                )

            self.transactions_table.fill(rows)

            self.transactions_table.sort_by(0, ascending=False)

        except Exception as e:

            QMessageBox.warning(self, "Stock History", str(e))

        finally:

            db.close()

    def _load_batches(self, db):

        today = date.today()
        soon = today + timedelta(days=60)

        rows = []
        ids = []

        for b in get_item_batches(db, self.item.id):

            expiry = b.expiry_date
            received = b.received_at

            expiry_cell = SortableItem(
                f"{expiry:%d/%m/%Y}" if expiry else "No expiry",
                expiry.toordinal() if expiry else 10 ** 9,
            )

            colours = (
                None if not expiry
                else EXPIRED if expiry < today
                else WARNING if expiry <= soon
                else None
            )

            if colours:
                expiry_cell.setBackground(QColor(colours[0]))
                expiry_cell.setForeground(QColor(colours[1]))

            rows.append([
                b.batch_number or "-",
                b.brand or "",
                b.supplier or "",
                expiry_cell,
                (str(b.quantity_received), b.quantity_received or 0),
                (str(b.quantity_remaining), b.quantity_remaining or 0),
                (f"{float(b.unit_cost):.2f}" if b.unit_cost is not None
                 else "", float(b.unit_cost or 0)),
                (f"{received:%d/%m/%Y}" if received else "",
                 received.timestamp() if received else 0),
            ])

            ids.append(b.id)

        self.batches_table.fill(rows, ids=ids)

        self.batches_table.sort_by(3, ascending=True)

    def write_off(self):

        batch_id = self.batches_table.selected_id()

        if batch_id is None:
            QMessageBox.information(
                self, "Write Off", "Select a batch first."
            )
            return

        left = int(self.batches_table.selected_text(5) or 0)

        quantity, ok = QInputDialog.getInt(
            self, "Write Off", f"Quantity to remove (up to {left}):",
            left, 1, max(left, 1)
        )

        if not ok:
            return

        reason, ok = QInputDialog.getText(
            self, "Write Off", "Reason (expired, damaged, lost...):",
            text="Expired"
        )

        if not ok:
            return

        db = SessionLocal()

        try:

            write_off_batch(db, batch_id, quantity, reason)

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, "Write Off", str(e))

            return

        finally:

            db.close()

        self.reload_item()
        self.refresh()
        self._changed()

    # ==================================================
    # SAVE
    # ==================================================

    def save_changes(self):

        try:

            reorder = int(self.reorder_input.text().strip() or "0")

            if reorder < 0:
                raise ValueError

        except ValueError:

            QMessageBox.warning(
                self,
                "Validation Error",
                "Reorder level must be a whole number, 0 or more."
            )

            return

        try:

            purchase = Decimal(self.purchase_input.text().strip() or "0")
            selling = Decimal(self.selling_input.text().strip() or "0")

            if purchase < 0 or selling < 0:
                raise InvalidOperation

        except (InvalidOperation, ValueError):

            QMessageBox.warning(
                self,
                "Validation Error",
                "Prices must be valid numbers, 0 or more."
            )

            return

        expiry = self.item.expiry_date

        try:
            supplier_id, supplier_text = self.supplier_picker.value()
        except ValueError as error:
            QMessageBox.warning(self, "Validation Error", str(error))
            return

        db = SessionLocal()

        try:

            # update_item needs the item loaded in THIS session.
            item = get_item_by_id(db, self.item.id)

            if not item:

                raise Exception("Inventory item not found.")

            update_item(
                db=db,
                item=item,
                item_name=self.name_input.text(),
                category_id=self.category_combo.currentData(),
                reorder_level=reorder,
                purchase_price=purchase,
                selling_price=selling,
                expiry_date=expiry,
                supplier=supplier_text,
                supplier_id=supplier_id,
                item_code=self.code_input.text()
            )

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        self.reload_item()
        self.code_input.setText(self.item.item_code)
        self.supplier_picker.set_supplier(
            self.item.supplier_id, legacy_name=self.item.supplier or ""
        )
        self.setWindowTitle(self.item.item_name)
        self._changed()

        QMessageBox.information(
            self, "Saved", "Item updated successfully."
        )

    # ==================================================
    # STOCK
    # ==================================================

    def add_stock(self):

        dialog = StockInDialog(self, self.item)

        if dialog.exec() != StockInDialog.DialogCode.Accepted:
            return

        quantity, details = dialog.result_values

        db = SessionLocal()

        try:

            stock_in(db, self.item.id, quantity, details)

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, "Stock In", str(e))

            return

        finally:

            db.close()

        self.reload_item()
        self.refresh()
        self._changed()

    def remove_stock(self):

        self._change_stock(stock_out, "Stock Out", "Quantity to remove:")

    def _change_stock(self, action, title, prompt):

        quantity, ok = QInputDialog.getInt(
            self, title, prompt, 1, 1, 1_000_000
        )

        if not ok:
            return

        db = SessionLocal()

        try:

            action(db, self.item.id, quantity)

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, title, str(e))

            return

        finally:

            db.close()

        self.reload_item()
        self.refresh()
        self._changed()

    def _changed(self):

        if self.on_changed:
            self.on_changed()
