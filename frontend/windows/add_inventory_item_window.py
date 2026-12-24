from decimal import Decimal, InvalidOperation

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLineEdit,
    QPushButton,
    QComboBox,
    QDateEdit,
    QInputDialog,
    QMessageBox
)

from backend.database.db import SessionLocal

from backend.services.inventory_service import (
    create_item,
    create_category,
    get_all_categories
)

from frontend.widgets.supplier_picker import SupplierPicker
from frontend.widgets.theme import app_palette


NO_EXPIRY = QDate(2000, 1, 1)


class AddInventoryItemWindow(QWidget):

    def __init__(self, on_saved=None):

        """on_saved: optional function called after an item is saved."""

        super().__init__()

        self.on_saved = on_saved

        self.setPalette(app_palette())

        self.setWindowTitle("Add Inventory Item")

        self.resize(680, 430)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(25, 25, 25, 25)
        main_layout.setSpacing(10)

        title = QLabel("New Inventory Item")
        title.setObjectName("page_title")
        main_layout.addWidget(title)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        # Row 0
        form.addWidget(QLabel("Item Code"), 0, 0)
        self.code_input = QLineEdit("Assigned automatically")
        self.code_input.setEnabled(False)
        form.addWidget(self.code_input, 0, 1)

        form.addWidget(QLabel("Item Name *"), 0, 2)
        self.name_input = QLineEdit()
        form.addWidget(self.name_input, 0, 3)

        # Row 1
        form.addWidget(QLabel("Category"), 1, 0)

        category_row = QHBoxLayout()
        self.category_combo = QComboBox()
        category_row.addWidget(self.category_combo, 1)

        self.new_category_button = QPushButton("+")
        self.new_category_button.setToolTip("Add a new category")
        self.new_category_button.setFixedWidth(34)
        self.new_category_button.clicked.connect(self.add_category)
        category_row.addWidget(self.new_category_button)

        form.addLayout(category_row, 1, 1)

        form.addWidget(QLabel("Supplier"), 1, 2)
        self.supplier_picker = SupplierPicker()
        form.addWidget(self.supplier_picker, 1, 3)

        # Row 2
        form.addWidget(QLabel("Quantity *"), 2, 0)
        self.quantity_input = QLineEdit()
        self.quantity_input.setPlaceholderText("0")
        form.addWidget(self.quantity_input, 2, 1)

        form.addWidget(QLabel("Reorder Level"), 2, 2)
        self.reorder_input = QLineEdit()
        self.reorder_input.setPlaceholderText("0")
        form.addWidget(self.reorder_input, 2, 3)

        # Row 3
        form.addWidget(QLabel("Purchase Price"), 3, 0)
        self.purchase_input = QLineEdit()
        self.purchase_input.setPlaceholderText("0.00")
        form.addWidget(self.purchase_input, 3, 1)

        form.addWidget(QLabel("Selling Price"), 3, 2)
        self.selling_input = QLineEdit()
        self.selling_input.setPlaceholderText("0.00")
        form.addWidget(self.selling_input, 3, 3)

        # Row 4
        form.addWidget(QLabel("Expiry Date"), 4, 0)

        expiry_row = QHBoxLayout()

        self.expiry_input = QDateEdit()
        self.expiry_input.setCalendarPopup(True)
        self.expiry_input.setDisplayFormat("dd/MM/yyyy")
        # The earliest date stands for "no expiry date" and shows that text.
        self.expiry_input.setMinimumDate(NO_EXPIRY)
        self.expiry_input.setSpecialValueText("No expiry")
        self.expiry_input.setDate(NO_EXPIRY)
        expiry_row.addWidget(self.expiry_input, 1)

        self.clear_expiry_button = QPushButton("Clear")
        self.clear_expiry_button.setToolTip("Item has no expiry date")
        self.clear_expiry_button.clicked.connect(
            lambda: self.expiry_input.setDate(NO_EXPIRY)
        )
        expiry_row.addWidget(self.clear_expiry_button)

        form.addLayout(expiry_row, 4, 1)

        main_layout.addLayout(form)
        main_layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()

        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.close)
        buttons.addWidget(self.cancel_button)

        self.save_button = QPushButton("Save Item")
        self.save_button.clicked.connect(self.save_item)
        buttons.addWidget(self.save_button)

        main_layout.addLayout(buttons)

        self.load_categories()

    # --------------------------------------------------

    def load_categories(self, select_id=None):

        db = SessionLocal()

        try:

            self.category_combo.clear()
            self.category_combo.addItem("No category", None)

            for category in get_all_categories(db):
                self.category_combo.addItem(category.name, category.id)

            if select_id is not None:

                index = self.category_combo.findData(select_id)

                if index >= 0:
                    self.category_combo.setCurrentIndex(index)

        finally:

            db.close()

    def add_category(self):

        name, ok = QInputDialog.getText(
            self, "New Category", "Category name:"
        )

        if not ok or not name.strip():
            return

        db = SessionLocal()

        try:

            category = create_category(db, name)

            new_id = category.id

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, "Category", str(e))

            return

        finally:

            db.close()

        self.load_categories(select_id=new_id)

    # --------------------------------------------------

    def _whole_number(self, field, label, default=None):

        text = field.text().strip()

        if not text and default is not None:
            return default

        try:
            value = int(text)

            if value < 0:
                raise ValueError

            return value

        except ValueError:

            QMessageBox.warning(
                self,
                "Validation Error",
                f"{label} must be a whole number, 0 or more."
            )

            field.setFocus()

            return None

    def _price(self, field, label):

        try:
            value = Decimal(field.text().strip() or "0")

            if value < 0 or not value.is_finite():
                raise InvalidOperation

            return value

        except (InvalidOperation, ValueError):

            QMessageBox.warning(
                self,
                "Validation Error",
                f"{label} must be a valid number, 0 or more."
            )

            field.setFocus()

            return None

    def save_item(self):

        name = self.name_input.text().strip()

        if not name:
            QMessageBox.warning(
                self, "Validation Error", "Item name is required."
            )
            self.name_input.setFocus()
            return

        quantity = self._whole_number(
            self.quantity_input, "Quantity", default=0
        )

        if quantity is None:
            return

        reorder = self._whole_number(
            self.reorder_input, "Reorder level", default=0
        )

        if reorder is None:
            return

        purchase = self._price(self.purchase_input, "Purchase price")

        if purchase is None:
            return

        selling = self._price(self.selling_input, "Selling price")

        if selling is None:
            return

        expiry = (
            None
            if self.expiry_input.date() == NO_EXPIRY
            else self.expiry_input.date().toPyDate()
        )

        try:
            supplier_id, supplier_text = self.supplier_picker.value()
        except ValueError as error:
            QMessageBox.warning(self, "Validation Error", str(error))
            return

        db = SessionLocal()

        try:

            create_item(
                db=db,
                item_code=None,
                item_name=name,
                category_id=self.category_combo.currentData(),
                quantity=quantity,
                reorder_level=reorder,
                purchase_price=purchase,
                selling_price=selling,
                expiry_date=expiry,
                supplier=supplier_text,
                supplier_id=supplier_id
            )

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        if self.on_saved:
            self.on_saved()

        QMessageBox.information(
            self, "Saved", "Item saved successfully."
        )

        self.close()
