from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QComboBox,
    QCompleter,
    QPushButton,
    QMessageBox
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.inventory_service import (
    get_all_items,
    get_item_by_id,
    stock_in
)

from frontend.widgets.theme import app_palette
from frontend.windows.stock_in_dialog import BatchForm


class ReceiveStockWindow(QWidget):

    def __init__(self, on_received=None):

        """on_received: optional function called after stock is added."""

        super().__init__()

        self.on_received = on_received

        self.setPalette(app_palette())

        self.setWindowTitle("Receive Stock")

        self.resize(520, 520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(8)

        title = QLabel("Receive Stock")
        title.setObjectName("page_title")
        layout.addWidget(title)

        layout.addWidget(QLabel("Inventory Item"))

        self.item_combo = QComboBox()
        self.item_combo.setEditable(True)
        self.item_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.item_combo.lineEdit().setPlaceholderText(
            "Type an item code or name..."
        )

        completer = self.item_combo.completer()
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion
        )

        layout.addWidget(self.item_combo)

        self.item_combo.currentIndexChanged.connect(self.item_chosen)

        self.form = BatchForm()
        layout.addWidget(self.form)

        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        buttons.addWidget(close_button)

        self.receive_button = QPushButton("Receive Stock")
        self.receive_button.clicked.connect(self.receive_stock)
        self.receive_button.setEnabled(can("inventory.stock_in"))
        buttons.addWidget(self.receive_button)

        layout.addLayout(buttons)

        self.load_items()

    def load_items(self):

        db = SessionLocal()

        try:

            self.item_combo.clear()

            for item in get_all_items(db):

                self.item_combo.addItem(
                    f"{item.item_code} - {item.item_name} "
                    f"(in stock: {item.quantity or 0})",
                    item.id
                )

            self.item_combo.setCurrentIndex(-1)

        except Exception as e:

            QMessageBox.warning(self, "Items", str(e))

        finally:

            db.close()

    def item_chosen(self):

        """Offer the item's usual supplier and last cost."""

        item_id = self.item_combo.currentData()

        if item_id is None:
            return

        db = SessionLocal()

        try:

            item = get_item_by_id(db, item_id)

            if item:
                self.form.prefill(
                    item.supplier_id, item.supplier or "",
                    item.purchase_price
                )

        finally:
            db.close()

    def selected_item_id(self):

        index = self.item_combo.findText(
            self.item_combo.currentText(),
            Qt.MatchFlag.MatchFixedString
        )

        return self.item_combo.itemData(index) if index >= 0 else None

    def receive_stock(self):

        item_id = self.selected_item_id()

        if item_id is None:

            QMessageBox.warning(
                self,
                "Validation",
                "Please choose an item from the list."
            )

            return

        try:
            quantity, details = self.form.values()
        except ValueError as error:
            QMessageBox.warning(self, "Validation", str(error))
            return

        db = SessionLocal()

        try:

            stock_in(db, item_id, quantity, details)

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        QMessageBox.information(self, "Success", "Stock received.")

        self.form.reset()

        self.load_items()

        if self.on_received:
            self.on_received()
