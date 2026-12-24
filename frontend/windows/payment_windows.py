from datetime import date

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services import document_service
from backend.services.clinic_info_service import get_clinic_info
from backend.services.payment_service import (
    METHODS,
    add_discount,
    add_payment,
    get_invoice_payments,
    get_receipt_data,
    refund_payment,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.theme import DANGER, app_palette
from frontend.windows.print_documents import (
    ask_save_path,
    open_file,
    safe_file_name,
)


def print_receipt(parent, payment_id):

    """Save the receipt of one payment as a PDF and open it."""

    db = SessionLocal()

    try:
        data = get_receipt_data(db, payment_id)
        info = get_clinic_info(db)
    except Exception as error:
        QMessageBox.warning(parent, "Receipt", str(error))
        return
    finally:
        db.close()

    path = ask_save_path(
        parent, safe_file_name(f"Receipt {data['number']}") + ".pdf"
    )

    if not path:
        return

    try:
        document_service.receipt_pdf(info, data, path)
    except Exception as error:
        QMessageBox.warning(parent, "Receipt", f"Could not make the PDF:\n{error}")
        return

    open_file(path)


class PaymentDialog(QDialog):

    """Amount, method and a note: used for payments and for refunds."""

    def __init__(self, parent, balance, refund=False):
        super().__init__(parent)

        self.refund = refund

        self.setWindowTitle("Refund" if refund else "Add Payment")
        self.setMinimumWidth(420)

        form = QFormLayout(self)

        hint = QLabel(
            f"Paid so far: {balance:,.2f} EGP" if refund
            else f"Left to pay: {balance:,.2f} EGP"
        )
        hint.setObjectName("secondary_text")
        form.addRow(hint)

        self.amount = QLineEdit(f"{balance:.2f}")
        self.amount.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        form.addRow("Amount (EGP)", self.amount)

        self.method = QComboBox()
        self.method.addItems(METHODS)
        form.addRow("Returned by" if refund else "Paid by", self.method)

        self.text = QLineEdit()
        self.text.setMaxLength(100 if not refund else 200)

        if refund:
            self.text.setPlaceholderText("Reason (required)")
            form.addRow("Reason", self.text)
        else:
            self.text.setPlaceholderText("Card / transfer number (optional)")
            form.addRow("Reference", self.text)

        self.print_box = None

        if not refund:

            from PyQt6.QtWidgets import QCheckBox

            self.print_box = QCheckBox("Print the receipt")
            self.print_box.setChecked(True)
            form.addRow("", self.print_box)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.amount.selectAll()
        self.amount.setFocus()

    def values(self):

        return {
            "amount": self.amount.text(),
            "method": self.method.currentText(),
            "text": self.text.text(),
            "print": bool(self.print_box and self.print_box.isChecked()),
        }


class DiscountDialog(QDialog):

    def __init__(self, parent, total):
        super().__init__(parent)

        self.setWindowTitle("Discount")
        self.setMinimumWidth(400)

        form = QFormLayout(self)

        hint = QLabel(f"Invoice total: {total:,.2f} EGP")
        hint.setObjectName("secondary_text")
        form.addRow(hint)

        row = QHBoxLayout()
        self.by_percent = QRadioButton("Percent (%)")
        self.by_amount = QRadioButton("Amount (EGP)")
        self.by_percent.setChecked(True)
        row.addWidget(self.by_percent)
        row.addWidget(self.by_amount)
        form.addRow(row)

        self.value = QLineEdit()
        self.value.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        form.addRow("Discount", self.value)

        self.reason = QLineEdit()
        self.reason.setMaxLength(80)
        self.reason.setPlaceholderText("Reason (required)")
        form.addRow("Reason", self.reason)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

        self.value.setFocus()

    def values(self):

        return {
            "percent": self.value.text() if self.by_percent.isChecked()
            else None,
            "amount": self.value.text() if self.by_amount.isChecked()
            else None,
            "reason": self.reason.text(),
        }


class PaymentsWindow(QWidget):

    """All payments of one invoice, with receipts and refunds."""

    def __init__(self, invoice, on_changed=None):
        super().__init__()

        self.invoice = invoice
        self.on_changed = on_changed

        self.setPalette(app_palette())
        self.setWindowTitle(f"Payments - {invoice.invoice_number}")
        self.resize(720, 460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)

        title = QLabel(f"Payments of {invoice.invoice_number}")
        title.setObjectName("page_title")
        layout.addWidget(title)

        self.summary = QLabel("")
        self.summary.setObjectName("secondary_text")
        layout.addWidget(self.summary)

        self.table = DataTable(
            ["Receipt", "Date", "Method", "Amount", "By", "Note"]
        )
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()

        self.print_button = QPushButton("Print Receipt")
        self.print_button.clicked.connect(self.print_selected)
        buttons.addWidget(self.print_button)

        self.refund_button = QPushButton("Refund")
        self.refund_button.clicked.connect(self.refund)
        self.refund_button.setVisible(can("payments.refund"))
        buttons.addWidget(self.refund_button)

        buttons.addStretch()

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        buttons.addWidget(close_button)

        layout.addLayout(buttons)

        self.reload()

    def reload(self):

        db = SessionLocal()

        try:

            payments = get_invoice_payments(db, self.invoice.id)

            paid = sum(float(p.amount) for p in payments)

            rows = []

            for p in payments:

                when = p.paid_at

                amount_item = SortableItem(
                    f"{float(p.amount):,.2f}", float(p.amount)
                )

                if p.amount < 0:
                    from PyQt6.QtGui import QBrush, QColor
                    amount_item.setBackground(QBrush(QColor(DANGER[0])))
                    amount_item.setForeground(QBrush(QColor(DANGER[1])))

                rows.append([
                    p.receipt_number,
                    (f"{when.astimezone():%d/%m/%Y  %H:%M}" if when else "",
                     when.timestamp() if when else 0),
                    p.method, amount_item, p.received_by or "",
                    p.note or p.reference or "",
                ])

            self.table.fill(rows, ids=[p.id for p in payments])

            total = float(self.invoice.total_amount or 0)

            self.summary.setText(
                f"Total {total:,.2f}   |   Paid {paid:,.2f}   |   "
                f"Left {total - paid:,.2f} EGP"
            )

            self._paid = paid

        except Exception as error:
            QMessageBox.warning(self, "Payments", str(error))

        finally:
            db.close()

    def print_selected(self):

        payment_id = self.table.selected_id()

        if payment_id is None:
            QMessageBox.information(
                self, "Receipt", "Select a payment first.")
            return

        print_receipt(self, payment_id)

    def refund(self):

        if getattr(self, "_paid", 0) <= 0:
            QMessageBox.information(
                self, "Refund", "Nothing has been paid on this invoice.")
            return

        dialog = PaymentDialog(self, self._paid, refund=True)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        values = dialog.values()

        db = SessionLocal()

        try:
            refund_payment(
                db, self.invoice.id, values["amount"], values["method"],
                values["text"]
            )
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Refund", str(error))
            return
        finally:
            db.close()

        self.reload()

        if self.on_changed:
            self.on_changed()
