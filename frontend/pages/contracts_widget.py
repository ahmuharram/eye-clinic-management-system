from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.services.contract_service import (
    add_contract,
    list_contract_prices,
    list_contracts,
    set_contract_price,
    update_contract,
)
from backend.services.service_price_service import get_service_prices
from frontend.widgets.data_table import DataTable, SortableItem


class _Form(QDialog):

    def __init__(self, parent, title, rows):
        super().__init__(parent)

        self.setWindowTitle(title)
        self.setMinimumWidth(380)

        layout = QVBoxLayout(self)
        form = QFormLayout()

        for text, widget in rows:
            form.addRow(text, widget)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ContractsWidget(QWidget):

    """Contract types, and the special prices of each."""

    def __init__(self):
        super().__init__()

        self.contracts = []

        layout = QHBoxLayout(self)

        left = QVBoxLayout()

        left.addWidget(QLabel("Contract Types"))

        self.contract_table = DataTable(["Contract", "Active"])
        self.contract_table.itemSelectionChanged.connect(self.load_prices)
        left.addWidget(self.contract_table, 1)

        row = QHBoxLayout()

        add = QPushButton("＋ Add")
        add.clicked.connect(self.new_contract)
        row.addWidget(add)

        edit = QPushButton("Edit")
        edit.clicked.connect(self.edit_contract)
        row.addWidget(edit)

        left.addLayout(row)

        layout.addLayout(left, 1)

        right = QVBoxLayout()

        self.prices_title = QLabel("Special Prices")
        right.addWidget(self.prices_title)

        self.price_table = DataTable(
            ["Service", "Category", "List Price", "Contract Price"]
        )
        right.addWidget(self.price_table, 1)

        note = QLabel(
            "A service with no special price uses the normal price list. "
            "Prices apply to lines added after the contract is chosen on "
            "the invoice."
        )
        note.setWordWrap(True)
        note.setObjectName("secondary_text")
        right.addWidget(note)

        row = QHBoxLayout()

        set_button = QPushButton("Set / Change Price...")
        set_button.clicked.connect(self.change_price)
        row.addWidget(set_button)

        remove = QPushButton("Remove Special Price")
        remove.clicked.connect(self.remove_price)
        row.addWidget(remove)

        right.addLayout(row)

        layout.addLayout(right, 2)

        self.refresh()

    def _run(self, work):

        db = SessionLocal()

        try:
            return work(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Contracts", str(error))
            return None
        finally:
            db.close()

    def refresh(self, *_):

        contracts = self._run(
            lambda db: [(c.id, c.name, c.active) for c in list_contracts(db)]
        )

        if contracts is None:
            return

        self.contracts = contracts

        self.contract_table.fill(
            [[name, "Yes" if active else "No"]
             for _id, name, active in contracts],
            ids=[c[0] for c in contracts],
        )

    def _selected(self):

        contract_id = self.contract_table.selected_id()

        return next((c for c in self.contracts if c[0] == contract_id), None)

    def load_prices(self, *_):

        contract = self._selected()

        if not contract:
            self.price_table.fill([])
            return

        self.prices_title.setText(f"Special Prices - {contract[1]}")

        rows = self._run(lambda db: list_contract_prices(db, contract[0]))

        if rows is None:
            return

        self.price_table.fill(
            [
                [r["service"], r["category"] or "",
                 SortableItem(f"{r['list_price']:,.2f}",
                              float(r["list_price"])),
                 SortableItem(f"{r['price']:,.2f}", float(r["price"]))]
                for r in rows
            ],
            ids=[r["service_id"] for r in rows],
        )

    def new_contract(self):

        name = QLineEdit()

        if _Form(self, "Add Contract", [("Name *", name)]).exec() \
                != QDialog.DialogCode.Accepted:
            return

        self._run(lambda db: add_contract(db, name.text()))
        self.refresh()

    def edit_contract(self):

        contract = self._selected()

        if not contract:
            QMessageBox.information(
                self, "Contracts", "Please select a contract first."
            )
            return

        name = QLineEdit(contract[1])
        active = QCheckBox("Active")
        active.setChecked(contract[2])

        if _Form(self, "Edit Contract",
                 [("Name *", name), ("", active)]).exec() \
                != QDialog.DialogCode.Accepted:
            return

        self._run(
            lambda db: update_contract(
                db, contract[0], name.text(), active.isChecked())
        )

        self.refresh()

    def change_price(self):

        contract = self._selected()

        if not contract:
            QMessageBox.information(
                self, "Contracts", "Please select a contract first."
            )
            return

        services = self._run(
            lambda db: [(s.id, s.name, s.price)
                        for s in get_service_prices(db)]
        ) or []

        combo = QComboBox()

        for service_id, name, price in services:
            combo.addItem(f"{name}  ({price:,.2f})", service_id)

        # editing an existing row: start on its service
        selected = self.price_table.selected_id()

        if selected is not None:
            index = combo.findData(selected)

            if index >= 0:
                combo.setCurrentIndex(index)

        price = QLineEdit()

        if _Form(self, f"Price - {contract[1]}",
                 [("Service", combo), ("Contract price *", price)]).exec() \
                != QDialog.DialogCode.Accepted:
            return

        self._run(
            lambda db: set_contract_price(
                db, contract[0], combo.currentData(), price.text())
        )

        self.load_prices()

    def remove_price(self):

        contract = self._selected()
        service_id = self.price_table.selected_id()

        if not contract or service_id is None:
            QMessageBox.information(
                self, "Contracts", "Please select a price first."
            )
            return

        self._run(
            lambda db: set_contract_price(db, contract[0], service_id, None)
        )

        self.load_prices()
