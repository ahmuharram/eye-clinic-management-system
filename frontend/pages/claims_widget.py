from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QAbstractItemView,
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
from backend.services.contract_service import (
    claim_candidates,
    create_claim,
    list_claims,
    list_contracts,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.windows.claim_window import ClaimWindow


def _fmt(value):

    return f"{value:,.2f}"


class ClaimsWidget(QWidget):

    """Unpaid contract invoices -> claims -> money collected."""

    def __init__(self):
        super().__init__()

        self.windows = []

        layout = QVBoxLayout(self)

        bar = QHBoxLayout()

        bar.addWidget(QLabel("Contract"))

        self.contract_combo = QComboBox()
        self.contract_combo.currentIndexChanged.connect(self.load_candidates)
        bar.addWidget(self.contract_combo)

        bar.addStretch()

        layout.addLayout(bar)

        layout.addWidget(QLabel(
            "Unpaid invoices of this contract (select the ones to claim)"
        ))

        self.candidate_table = DataTable(
            ["Invoice", "Patient", "Date", "Total", "Paid", "Balance"]
        )
        self.candidate_table.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
        )
        layout.addWidget(self.candidate_table, 1)

        row = QHBoxLayout()

        self.notes_input = QLineEdit()
        self.notes_input.setPlaceholderText("Note (optional)")
        row.addWidget(self.notes_input, 1)

        create = QPushButton("Create Claim from Selected")
        create.clicked.connect(self.create)
        row.addWidget(create)

        layout.addLayout(row)

        layout.addWidget(QLabel("Claims"))

        self.claim_table = DataTable(
            ["Claim", "Contract", "Date", "Invoices", "Total", "Collected",
             "Still Owed", "Status"]
        )
        self.claim_table.itemDoubleClicked.connect(lambda _i: self.open())
        layout.addWidget(self.claim_table, 1)

        row = QHBoxLayout()

        open_button = QPushButton("Open Claim")
        open_button.clicked.connect(self.open)
        row.addWidget(open_button)

        row.addStretch()

        layout.addLayout(row)

        self._load_contracts()
        self.refresh()

    def _run(self, work):

        db = SessionLocal()

        try:
            return work(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Claims", str(error))
            return None
        finally:
            db.close()

    def _load_contracts(self):

        contracts = self._run(
            lambda db: [(c.id, c.name)
                        for c in list_contracts(db, include_inactive=False)]
        ) or []

        self.contract_combo.blockSignals(True)
        self.contract_combo.clear()

        for contract_id, name in contracts:
            self.contract_combo.addItem(name, contract_id)

        self.contract_combo.blockSignals(False)

    def refresh(self, *_):

        self.load_candidates()
        self.load_claims()

    def load_candidates(self, *_):

        contract_id = self.contract_combo.currentData()

        if contract_id is None:
            self.candidate_table.fill([])
            return

        rows = self._run(lambda db: claim_candidates(db, contract_id))

        if rows is None:
            return

        self.candidate_table.fill(
            [
                [
                    r["number"], r["patient"],
                    f"{r['date']:%d/%m/%Y}" if r["date"] else "",
                    SortableItem(_fmt(r["total"]), float(r["total"])),
                    SortableItem(_fmt(r["paid"]), float(r["paid"])),
                    SortableItem(_fmt(r["balance"]), float(r["balance"])),
                ]
                for r in rows
            ],
            ids=[r["id"] for r in rows],
        )

    def load_claims(self):

        rows = self._run(lambda db: list_claims(db))

        if rows is None:
            return

        self.claim_table.fill(
            [
                [
                    r["claim_no"], r["contract"], f"{r['date']:%d/%m/%Y}",
                    SortableItem(str(r["count"]), r["count"]),
                    SortableItem(_fmt(r["total"]), float(r["total"])),
                    SortableItem(_fmt(r["paid"]), float(r["paid"])),
                    SortableItem(_fmt(r["balance"]), float(r["balance"])),
                    "Open" if r["status"] == "open" else "Closed",
                ]
                for r in rows
            ],
            ids=[r["id"] for r in rows],
        )

    def create(self):

        contract_id = self.contract_combo.currentData()

        table = self.candidate_table

        ids = [
            table.item(index.row(), 0).data(Qt.ItemDataRole.UserRole)
            for index in table.selectionModel().selectedRows()
        ]

        if contract_id is None or not ids:
            QMessageBox.information(
                self, "Claims", "Select at least one invoice first."
            )
            return

        claim = self._run(
            lambda db: create_claim(
                db, contract_id, ids, self.notes_input.text())
        )

        if claim is None:
            return

        self.notes_input.clear()
        self.refresh()
        self._open(claim.id)

    def open(self):

        claim_id = self.claim_table.selected_id()

        if claim_id is None:
            QMessageBox.information(
                self, "Claims", "Please select a claim first."
            )
            return

        self._open(claim_id)

    def _open(self, claim_id):

        window = ClaimWindow(claim_id, on_changed=self.refresh)
        self.windows.append(window)
        window.show()
