from datetime import date

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from frontend.widgets.supplier_picker import SupplierPicker

NO_EXPIRY = QDate(2000, 1, 1)


class BatchForm(QWidget):

    """The details of one delivery: quantity, lot, brand, expiry, cost."""

    def __init__(self):
        super().__init__()

        form = QFormLayout(self)
        form.setContentsMargins(0, 0, 0, 0)

        self.quantity_input = QSpinBox()
        self.quantity_input.setRange(1, 1_000_000)
        form.addRow("Quantity Received *", self.quantity_input)

        self.lot_input = QLineEdit()
        self.lot_input.setMaxLength(50)
        self.lot_input.setPlaceholderText("Lot number on the box (optional)")
        form.addRow("Batch / Lot No.", self.lot_input)

        self.brand_input = QLineEdit()
        self.brand_input.setMaxLength(100)
        self.brand_input.setPlaceholderText("Brand or manufacturer (optional)")
        form.addRow("Brand", self.brand_input)

        expiry_row = QHBoxLayout()

        self.expiry_input = QDateEdit()
        self.expiry_input.setCalendarPopup(True)
        self.expiry_input.setDisplayFormat("dd/MM/yyyy")
        self.expiry_input.setMinimumDate(NO_EXPIRY)
        self.expiry_input.setSpecialValueText("No expiry")
        self.expiry_input.setDate(NO_EXPIRY)
        expiry_row.addWidget(self.expiry_input, 1)

        clear = QPushButton("Clear")
        clear.clicked.connect(lambda: self.expiry_input.setDate(NO_EXPIRY))
        expiry_row.addWidget(clear)

        form.addRow("Expiry Date", expiry_row)

        self.supplier_picker = SupplierPicker()
        form.addRow("Supplier", self.supplier_picker)

        self.cost_input = QLineEdit()
        self.cost_input.setPlaceholderText("Price paid per unit (optional)")
        form.addRow("Cost per Unit", self.cost_input)

        self.note_input = QLineEdit()
        self.note_input.setMaxLength(200)
        form.addRow("Note", self.note_input)

    def prefill(self, supplier_id=None, supplier_name="", cost=None):

        self.supplier_picker.set_supplier(
            supplier_id, legacy_name=supplier_name or ""
        )

        self.cost_input.setText(
            f"{float(cost):.2f}" if cost else ""
        )

    def reset(self):

        self.quantity_input.setValue(1)
        self.lot_input.clear()
        self.brand_input.clear()
        self.expiry_input.setDate(NO_EXPIRY)
        self.note_input.clear()

    def values(self):

        """(quantity, details). Raises ValueError with a readable text."""

        expiry = (
            None if self.expiry_input.date() == NO_EXPIRY
            else self.expiry_input.date().toPyDate()
        )

        if expiry and expiry < date.today():
            raise ValueError(
                "The expiry date is in the past. Expired stock cannot be "
                "received."
            )

        cost_text = self.cost_input.text().strip().replace(",", ".")

        if cost_text:

            try:
                if float(cost_text) < 0:
                    raise ValueError
            except ValueError:
                raise ValueError("The cost must be a number, 0 or more.")

        supplier_id, supplier_text = self.supplier_picker.value()

        return self.quantity_input.value(), {
            "batch_number": self.lot_input.text(),
            "brand": self.brand_input.text(),
            "expiry_date": expiry,
            "supplier_id": supplier_id,
            "supplier": supplier_text,
            "unit_cost": cost_text or None,
            "note": self.note_input.text(),
        }


class StockInDialog(QDialog):

    """Receive a delivery of one item."""

    def __init__(self, parent, item):
        super().__init__(parent)

        self.setWindowTitle(f"Stock In - {item.item_name}")
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)

        hint = QLabel(
            f"{item.item_name}   (in stock: {item.quantity or 0})"
        )
        hint.setObjectName("secondary_text")
        layout.addWidget(hint)

        self.form = BatchForm()
        self.form.prefill(
            item.supplier_id, item.supplier or "", item.purchase_price
        )
        layout.addWidget(self.form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.result_values = None

    def _accept(self):

        from PyQt6.QtWidgets import QMessageBox

        try:
            self.result_values = self.form.values()
        except ValueError as error:
            QMessageBox.warning(self, "Stock In", str(error))
            return

        self.accept()
