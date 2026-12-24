from PyQt6.QtWidgets import (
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
from backend.services import document_service
from backend.services.clinic_info_service import get_clinic_info
from backend.services.contract_service import (
    CLAIM_METHODS,
    close_claim,
    collect_claim,
    get_claim,
    remove_from_claim,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.stat_card import StatCard
from frontend.widgets.theme import app_palette
from frontend.windows.print_documents import (
    ask_save_path,
    open_file,
    safe_file_name,
)


def _fmt(value):

    return f"{value:,.2f}"


class ClaimWindow(QWidget):

    """One claim: its invoices, collecting money, closing, printing."""

    def __init__(self, claim_id, on_changed=None):
        super().__init__()

        self.claim_id = claim_id
        self.on_changed = on_changed
        self.data = None

        self.setPalette(app_palette())
        self.resize(900, 640)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        self.title = QLabel("")
        self.title.setObjectName("page_title")
        layout.addWidget(self.title)

        self.subtitle = QLabel("")
        self.subtitle.setObjectName("secondary_text")
        self.subtitle.setWordWrap(True)
        layout.addWidget(self.subtitle)

        cards = QHBoxLayout()
        self.cards = {}

        for key, label, icon in (
            ("total", "Claim Total", "🧾"),
            ("paid", "Collected", "💵"),
            ("balance", "Still Owed", "⏳"),
        ):
            card = StatCard(label, "0.00", icon)
            self.cards[key] = card
            cards.addWidget(card)

        layout.addLayout(cards)

        self.table = DataTable(
            ["Invoice", "Patient", "Date", "Total", "Paid", "Balance",
             "Status"]
        )
        layout.addWidget(self.table, 1)

        collect = QHBoxLayout()

        self.amount_input = QLineEdit()
        self.amount_input.setPlaceholderText("Amount received")
        self.amount_input.setMaximumWidth(150)
        collect.addWidget(self.amount_input)

        self.method_combo = QComboBox()

        for method in CLAIM_METHODS:
            self.method_combo.addItem(method, method)

        collect.addWidget(self.method_combo)

        self.reference_input = QLineEdit()
        self.reference_input.setPlaceholderText("Reference / transfer no.")
        collect.addWidget(self.reference_input, 1)

        self.collect_button = QPushButton("Record Collection")
        self.collect_button.clicked.connect(self.collect)
        collect.addWidget(self.collect_button)

        layout.addLayout(collect)

        buttons = QHBoxLayout()

        self.remove_button = QPushButton("Remove Invoice from Claim")
        self.remove_button.clicked.connect(self.remove_invoice)
        buttons.addWidget(self.remove_button)

        self.close_button = QPushButton("Close Claim")
        self.close_button.clicked.connect(self.close_claim_clicked)
        buttons.addWidget(self.close_button)

        buttons.addStretch()

        pdf = QPushButton("Save as PDF")
        pdf.clicked.connect(self.save_pdf)
        buttons.addWidget(pdf)

        done = QPushButton("Close Window")
        done.clicked.connect(self.close)
        buttons.addWidget(done)

        layout.addLayout(buttons)

        self.reload()

    def _changed(self):

        self.reload()

        if self.on_changed:
            self.on_changed()

    def _run(self, work):

        db = SessionLocal()

        try:
            return work(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Claim", str(error))
            return None
        finally:
            db.close()

    def reload(self):

        data = self._run(lambda db: get_claim(db, self.claim_id))

        if data is None:
            return

        self.data = data

        status = "Open" if data["status"] == "open" else "Closed"

        self.setWindowTitle(f"Claim {data['claim_no']}")
        self.title.setText(f"Claim {data['claim_no']}  -  {data['contract']}")
        self.subtitle.setText(
            f"{data['date']:%d/%m/%Y}   {status}   {data['notes']}"
        )

        for key in ("total", "paid", "balance"):
            self.cards[key].set_value(_fmt(data[key]))

        self.table.fill(
            [
                [
                    i["number"], i["patient"],
                    f"{i['date']:%d/%m/%Y}" if i["date"] else "",
                    SortableItem(_fmt(i["total"]), float(i["total"])),
                    SortableItem(_fmt(i["paid"]), float(i["paid"])),
                    SortableItem(_fmt(i["balance"]), float(i["balance"])),
                    i["status"],
                ]
                for i in data["invoices"]
            ],
            ids=[i["id"] for i in data["invoices"]],
        )

        is_open = data["status"] == "open"

        for widget in (self.amount_input, self.method_combo,
                       self.reference_input, self.collect_button,
                       self.remove_button, self.close_button):
            widget.setEnabled(is_open)

    def collect(self):

        db = SessionLocal()

        try:
            collect_claim(
                db, self.claim_id, self.amount_input.text(),
                self.method_combo.currentData(),
                self.reference_input.text())
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Claim", str(error))
            return
        finally:
            db.close()

        self.amount_input.clear()
        self.reference_input.clear()

        self._changed()

    def remove_invoice(self):

        billing_id = self.table.selected_id()

        if billing_id is None:
            QMessageBox.information(
                self, "Claim", "Please select an invoice first."
            )
            return

        self._run(lambda db: remove_from_claim(db, self.claim_id, billing_id))

        self._changed()

    def close_claim_clicked(self):

        if self.data and self.data["balance"] > 0:

            if QMessageBox.question(
                self, "Claim",
                f"{_fmt(self.data['balance'])} EGP is still owed on this "
                "claim. Close it anyway?"
            ) != QMessageBox.StandardButton.Yes:
                return

        self._run(lambda db: close_claim(db, self.claim_id))

        self._changed()

    def save_pdf(self):

        if not self.data:
            return

        data = self.data

        path = ask_save_path(
            self, safe_file_name(f"Claim {data['claim_no']}") + ".pdf"
        )

        if not path:
            return

        db = SessionLocal()

        try:
            document_service.claim_pdf(get_clinic_info(db), data, path)
        except Exception as error:
            QMessageBox.warning(self, "Claim", str(error))
            return
        finally:
            db.close()

        open_file(path)
