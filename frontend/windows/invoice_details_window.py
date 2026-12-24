from decimal import Decimal, InvalidOperation

from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtGui import QColor, QDesktopServices
from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QComboBox,
    QCompleter,
    QSpinBox,
    QGroupBox,
    QFileDialog,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services import document_service
from backend.services.clinic_info_service import get_clinic_info
from backend.services.invoice_line_service import remove_invoice_item
from backend.services.invoice_print_service import get_invoice_print_data
from backend.services.payment_service import add_payment, add_discount
from frontend.windows.payment_windows import (
    DiscountDialog,
    PaymentDialog,
    PaymentsWindow,
    print_receipt,
)
from backend.services.service_price_service import get_service_prices

from backend.services.inventory_service import get_all_items

from backend.services.contract_service import (
    get_contract_price,
    get_invoice_contract,
    list_contracts,
    set_invoice_contract,
)
from backend.services.doctor_finance_service import (
    assign_line,
    auto_link_consumable,
    get_line_details,
)
from backend.services.doctor_service import get_active_doctors
from frontend.windows.line_details_dialog import LineDetailsDialog

from backend.services.billing_service import (
    add_invoice_item,
    add_inventory_item_to_invoice,
    get_invoice_items,
    get_invoice_by_number,
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.grouped_picker import GroupedPicker
from frontend.widgets.theme import (
    NEUTRAL,
    PAYMENT_COLORS as STATUS_COLORS,
    app_palette
)


class InvoiceDetailsWindow(QWidget):

    def __init__(self, invoice, on_changed=None):

        """on_changed: optional function called after the invoice changes."""

        super().__init__()

        self.invoice = invoice
        self.on_changed = on_changed

        self.can_edit = can("billing.edit")
        self.can_pay = can("billing.pay")

        self.setPalette(app_palette())

        self.setWindowTitle(f"Invoice {invoice.invoice_number}")

        self.resize(820, 680)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        # ----------------------------------
        # Header
        # ----------------------------------

        header = QHBoxLayout()

        title = QLabel(f"Invoice {invoice.invoice_number}")
        title.setObjectName("page_title")
        header.addWidget(title)

        header.addStretch()

        self.status_label = QLabel()
        header.addWidget(self.status_label)

        layout.addLayout(header)

        self.patient_label = QLabel()
        self.patient_label.setObjectName("secondary_text")
        layout.addWidget(self.patient_label)

        contract_row = QHBoxLayout()

        contract_row.addWidget(QLabel("Contract"))

        self.contract_combo = QComboBox()
        self.contract_combo.setMinimumWidth(220)
        self.contract_combo.currentIndexChanged.connect(
            self.contract_changed
        )
        contract_row.addWidget(self.contract_combo)

        self.contract_note = QLabel("")
        self.contract_note.setObjectName("secondary_text")
        contract_row.addWidget(self.contract_note, 1)

        layout.addLayout(contract_row)

        # ----------------------------------
        # Add from stock
        # ----------------------------------

        self.stock_group = QGroupBox("Add an item from inventory")

        stock_row = QHBoxLayout(self.stock_group)

        self.inventory_combo = GroupedPicker(
            "Pick from the list, or type a code, name or category..."
        )

        stock_row.addWidget(self.inventory_combo, 1)

        self.stock_quantity = QSpinBox()
        self.stock_quantity.setRange(1, 1_000_000)
        stock_row.addWidget(self.stock_quantity)

        self.add_stock_button = QPushButton("Add From Stock")
        self.add_stock_button.clicked.connect(self.add_inventory_item)
        stock_row.addWidget(self.add_stock_button)

        layout.addWidget(self.stock_group)

        # ----------------------------------
        # Add a manual line (consultation, procedure...)
        # ----------------------------------

        self.manual_group = QGroupBox("Add a service or other line")

        manual_layout = QVBoxLayout(self.manual_group)

        self.price_picker = GroupedPicker(
            "Price list: pick a service, or type to search..."
        )
        self.price_picker.chosen.connect(self.use_price_list_entry)
        manual_layout.addWidget(self.price_picker)

        manual_row = QHBoxLayout()
        manual_layout.addLayout(manual_row)

        self.description_input = QLineEdit()
        self.description_input.setPlaceholderText(
            "Description (e.g. Consultation)"
        )
        manual_row.addWidget(self.description_input, 1)

        self.quantity_input = QSpinBox()
        self.quantity_input.setRange(1, 1_000_000)
        manual_row.addWidget(self.quantity_input)

        self.price_input = QLineEdit()
        self.price_input.setPlaceholderText("Unit price")
        self.price_input.setMaximumWidth(110)
        manual_row.addWidget(self.price_input)

        self.add_line_button = QPushButton("Add Line")
        self.add_line_button.clicked.connect(self.add_item)
        manual_row.addWidget(self.add_line_button)

        layout.addWidget(self.manual_group)

        self.stock_group.setVisible(self.can_edit)
        self.manual_group.setVisible(self.can_edit)

        # ----------------------------------
        # Items
        # ----------------------------------

        self.items_table = DataTable(
            ["Description", "Doctor", "Eye", "Quantity", "Unit Price",
             "Total"]
        )

        table_header = self.items_table.horizontalHeader()

        for column in (1, 2, 3, 4, 5):
            table_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )

        table_header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        table_header.setStretchLastSection(False)

        layout.addWidget(self.items_table, 1)

        remove_row = QHBoxLayout()

        self.remove_button = QPushButton("Remove Selected Line")
        self.remove_button.clicked.connect(self.remove_selected_line)
        self.remove_button.setVisible(self.can_edit)
        remove_row.addWidget(self.remove_button)

        self.details_button = QPushButton("Doctor / Eye...")
        self.details_button.clicked.connect(self.edit_line_details)
        self.details_button.setVisible(self.can_edit)
        remove_row.addWidget(self.details_button)
        remove_row.addStretch()

        layout.addLayout(remove_row)

        # ----------------------------------
        # Footer
        # ----------------------------------

        footer = QHBoxLayout()

        self.total_label = QLabel()
        self.total_label.setObjectName("page_title")
        footer.addWidget(self.total_label)

        footer.addStretch()

        self.discount_button = QPushButton("Discount")
        self.discount_button.clicked.connect(self.give_discount)
        self.discount_button.setVisible(can("billing.discount"))
        footer.addWidget(self.discount_button)

        self.payments_button = QPushButton("Payments")
        self.payments_button.clicked.connect(self.show_payments)
        footer.addWidget(self.payments_button)

        self.pay_button = QPushButton("Add Payment")
        self.pay_button.clicked.connect(self.add_payment_clicked)
        self.pay_button.setVisible(self.can_pay)
        footer.addWidget(self.pay_button)

        self.pdf_button = QPushButton("Save as PDF")
        self.pdf_button.clicked.connect(self.export_pdf)
        footer.addWidget(self.pdf_button)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        footer.addWidget(close_button)

        layout.addLayout(footer)

        self.load_items()
        self.load_inventory()
        self.load_price_list()
        self.load_contract()

    # ==================================================
    # LOAD
    # ==================================================

    @property
    def is_paid(self):

        return self.invoice.payment_status == "Paid"

    def load_items(self):

        db = SessionLocal()

        try:

            invoice = get_invoice_by_number(
                db, self.invoice.invoice_number
            )

            if not invoice:

                QMessageBox.critical(self, "Error", "Invoice not found.")

                return

            self.invoice = invoice

            patient = invoice.patient

            self.patient_label.setText(
                f"Patient: {patient.first_name} {patient.last_name}"
                if patient else "Patient: -"
            )

            total = invoice.total_amount or 0
            paid = invoice.paid_amount or 0

            self.total_label.setText(
                f"Total: {total:.2f}   Paid: {paid:.2f}   "
                f"Balance: {total - paid:.2f} EGP"
            )

            self._show_status()

            rows = []

            try:
                details = get_line_details(db, invoice.id)
            except Exception:
                # doctor earnings tables not created yet
                db.rollback()
                details = {}

            for item in get_invoice_items(db, invoice.id):

                detail = details.get(item.id, {})
                doctor_text = detail.get("doctor", "")

                if detail.get("for_item_id"):
                    doctor_text = "(material)"

                eye_text = {"R": "Right eye", "L": "Left eye", "B": "Both eyes"}.get(
                    detail.get("eye", ""), ""
                )

                quantity = item.quantity or 0
                unit = item.unit_price or 0
                total = item.total_price or 0

                rows.append(
                    [
                        str(item.description),
                        doctor_text,
                        eye_text,
                        SortableItem(str(quantity), quantity),
                        SortableItem(f"{unit:.2f}", float(unit)),
                        SortableItem(f"{total:.2f}", float(total))
                    ]
                )

            self.items_table.fill(
                rows,
                ids=[item.id for item in get_invoice_items(db, invoice.id)]
            )

        except Exception as e:

            QMessageBox.critical(self, "Load Error", str(e))

        finally:

            db.close()

    def _show_status(self):

        status = self.invoice.payment_status or ""

        self.status_label.setText(status)

        background, text = STATUS_COLORS.get(status, NEUTRAL)

        self.status_label.setStyleSheet(
            f"background: {background}; color: {text}; "
            "border-radius: 10px; padding: 4px 12px; font-weight: 600;"
        )

        self.pay_button.setEnabled(not self.is_paid)
        self.discount_button.setEnabled(not self.is_paid)

        # A paid invoice is locked: no more lines can be added.
        editable = self.can_edit and not self.is_paid

        self.stock_group.setEnabled(editable)
        self.remove_button.setEnabled(editable)
        self.manual_group.setEnabled(editable)

    def load_inventory(self):

        db = SessionLocal()

        try:

            entries = []

            items = sorted(
                get_all_items(db),
                key=lambda i: (
                    (i.category.name if i.category else "Uncategorized")
                    .lower(),
                    (i.item_name or "").lower()
                )
            )

            for item in items:

                category = (
                    item.category.name if item.category else "Uncategorized"
                )

                entries.append((
                    category,
                    f"{item.item_code} - {item.item_name} "
                    f"(in stock: {item.quantity or 0})",
                    item.id,
                    item.supplier or "",
                ))

            self.inventory_combo.set_entries(entries)

        except Exception as e:

            QMessageBox.warning(self, "Inventory", str(e))

        finally:

            db.close()

    def load_price_list(self):

        self.prices = {}

        db = SessionLocal()

        try:

            entries = []

            for price in get_service_prices(db):

                self.prices[price.id] = price

                entries.append((
                    price.category or "General",
                    f"{price.name} - {float(price.price):,.2f}",
                    price.id,
                    "",
                ))

            self.price_picker.set_entries(entries)

        except Exception:
            # no price list yet (table not created): manual lines still work
            db.rollback()
            self.price_picker.set_entries([])

        finally:

            db.close()

    def use_price_list_entry(self, price_id):

        price = self.prices.get(price_id)

        if price is None:
            return

        unit_price = float(price.price)

        db = SessionLocal()

        try:
            special = get_contract_price(db, self.invoice.id, price_id)
        except Exception:
            db.rollback()
            special = None
        finally:
            db.close()

        if special is not None:
            unit_price = float(special)

        self.description_input.setText(price.name)
        self.price_input.setText(f"{unit_price:.2f}")
        self.quantity_input.setValue(1)
        self.price_input.setFocus()
        self.price_input.selectAll()

    def _changed(self):

        if self.on_changed:
            self.on_changed()

    # ==================================================
    # ACTIONS
    # ==================================================

    def add_item(self):

        description = self.description_input.text().strip()

        if not description:

            QMessageBox.warning(
                self, "Validation", "Please enter a description."
            )

            return

        try:

            price = Decimal(
                self.price_input.text().strip().replace(",", ".")
            )

            if price < 0 or not price.is_finite():
                raise InvalidOperation

        except InvalidOperation:

            QMessageBox.warning(
                self,
                "Validation",
                "Unit price must be a valid number, 0 or more."
            )

            self.price_input.setFocus()

            return

        db = SessionLocal()

        try:

            from_price_list = self.price_picker.selected_data() is not None

            new_line = add_invoice_item(
                db=db,
                billing_id=self.invoice.id,
                description=description,
                quantity=self.quantity_input.value(),
                unit_price=price
            )

            new_line_id = new_line.id

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        self.description_input.clear()
        self.price_input.clear()
        self.quantity_input.setValue(1)
        self.price_picker.clear_choice()

        self.load_items()
        self._changed()

        # a service from the price list: ask who did it right away
        if from_price_list and self.can_edit:
            self.edit_line_details(new_line_id)

    def remove_selected_line(self):

        item_id = self.items_table.selected_id()

        if item_id is None:

            QMessageBox.information(
                self, "Remove line", "Select a line in the list first."
            )

            return

        description = self.items_table.selected_text(0)

        answer = QMessageBox.question(
            self,
            "Remove line",
            f"Remove this line from the invoice?\n\n{description}\n\n"
            "Items taken from the inventory are returned to the stock."
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        db = SessionLocal()

        try:

            remove_invoice_item(db, self.invoice.id, item_id)

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        self.load_items()
        self.load_inventory()
        self._changed()

    def add_inventory_item(self):

        item_id = self.inventory_combo.selected_data()

        if item_id is None:

            QMessageBox.warning(
                self,
                "Validation",
                "Please choose an inventory item from the list."
            )

            return

        db = SessionLocal()

        try:

            stock_line = add_inventory_item_to_invoice(
                db=db,
                billing_id=self.invoice.id,
                inventory_item_id=item_id,
                quantity=self.stock_quantity.value()
            )

            stock_line_id = stock_line.id

            try:
                linked = auto_link_consumable(db, stock_line_id)
            except Exception:
                db.rollback()
                linked = True

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        self.stock_quantity.setValue(1)
        self.inventory_combo.clear_choice()

        self.load_items()
        self.load_inventory()
        self._changed()

        # several procedures on the invoice: ask which one it was used for
        if not linked and self.can_edit and self._procedure_lines(
            stock_line_id
        ):
            self.edit_line_details(stock_line_id, default_used_for=True)

    def load_contract(self):

        db = SessionLocal()

        try:
            contracts = [(c.id, c.name) for c in list_contracts(
                db, include_inactive=False)]

            current_id, current_name, claim_id = get_invoice_contract(
                db, self.invoice.id)

        except Exception:
            # contract tables not created yet: hide the choice
            db.rollback()
            self.contract_combo.setVisible(False)
            self.contract_note.setVisible(False)
            return

        finally:
            db.close()

        self.contract_combo.blockSignals(True)
        self.contract_combo.clear()
        self.contract_combo.addItem("Private (no contract)", None)

        for contract_id, name in contracts:
            self.contract_combo.addItem(name, contract_id)

        if current_id is not None and \
                self.contract_combo.findData(current_id) < 0:
            self.contract_combo.addItem(current_name, current_id)

        self.contract_combo.setCurrentIndex(
            max(0, self.contract_combo.findData(current_id)))

        self.contract_combo.blockSignals(False)

        self.contract_combo.setEnabled(self.can_edit and not claim_id)

        self.contract_note.setText(
            "In a claim" if claim_id else
            ("Paid later by the contract" if current_id else "")
        )

    def contract_changed(self, *_):

        contract_id = self.contract_combo.currentData()

        db = SessionLocal()

        try:
            set_invoice_contract(db, self.invoice.id, contract_id)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Contract", str(error))
            self.load_contract()
            return
        finally:
            db.close()

        self.load_contract()
        self._changed()

    def _procedure_lines(self, exclude_id):

        """(id, description) of the lines a material could be used for."""

        db = SessionLocal()

        try:
            details = get_line_details(db, self.invoice.id)

            return [
                (item.id, str(item.description))
                for item in get_invoice_items(db, self.invoice.id)
                if item.id != exclude_id
                and not details.get(item.id, {}).get("for_item_id")
                and item.inventory_item_id is None
            ]

        except Exception:
            db.rollback()
            return []

        finally:
            db.close()

    def edit_line_details(self, item_id=None, default_used_for=False):

        if not isinstance(item_id, int) or isinstance(item_id, bool):
            item_id = self.items_table.selected_id()

        if item_id is None:

            QMessageBox.information(
                self, "Line", "Please select a line first."
            )

            return

        db = SessionLocal()

        try:
            doctors = [
                (d.id, f"Dr. {d.first_name} {d.last_name}")
                for d in get_active_doctors(db)
            ]

            current = get_line_details(db, self.invoice.id).get(item_id)

            description = next(
                (str(i.description)
                 for i in get_invoice_items(db, self.invoice.id)
                 if i.id == item_id),
                "",
            )

        except Exception as e:
            db.rollback()
            QMessageBox.critical(self, "Error", str(e))
            return

        finally:
            db.close()

        dialog = LineDetailsDialog(
            self, description, doctors, self._procedure_lines(item_id),
            current, default_used_for
        )

        if dialog.exec() != LineDetailsDialog.DialogCode.Accepted:
            return

        values = dialog.result_values

        db = SessionLocal()

        try:
            assign_line(
                db, item_id, values["doctor_id"], values["eye"],
                values["kind"], values["for_item_id"]
            )

        except Exception as e:
            db.rollback()
            QMessageBox.critical(self, "Error", str(e))
            return

        finally:
            db.close()

        self.load_items()
        self._changed()

    def add_payment_clicked(self):

        balance = float(
            (self.invoice.total_amount or 0) - (self.invoice.paid_amount or 0)
        )

        if balance <= 0:
            QMessageBox.information(
                self, "Payment", "Nothing is left to pay on this invoice."
            )
            return

        dialog = PaymentDialog(self, balance)

        if dialog.exec() != PaymentDialog.DialogCode.Accepted:
            return

        values = dialog.values()

        db = SessionLocal()

        try:

            payment = add_payment(
                db, self.invoice.id, values["amount"], values["method"],
                values["text"]
            )

            payment_id = payment.id

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, "Payment", str(e))

            return

        finally:

            db.close()

        self.load_items()
        self._changed()

        if values["print"]:
            print_receipt(self, payment_id)

    def give_discount(self):

        dialog = DiscountDialog(self, float(self.invoice.total_amount or 0))

        if dialog.exec() != DiscountDialog.DialogCode.Accepted:
            return

        values = dialog.values()

        db = SessionLocal()

        try:

            add_discount(
                db, self.invoice.id, values["reason"],
                amount=values["amount"], percent=values["percent"]
            )

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, "Discount", str(e))

            return

        finally:

            db.close()

        self.load_items()
        self._changed()

    def show_payments(self):

        self._payments_window = PaymentsWindow(
            self.invoice,
            on_changed=lambda: (self.load_items(), self._changed()),
        )

        self._payments_window.show()

    def export_pdf(self):

        default_name = f"{self.invoice.invoice_number}.pdf"

        filename, _ = QFileDialog.getSaveFileName(
            self, "Save Invoice as PDF", default_name, "PDF files (*.pdf)"
        )

        if not filename:
            return

        db = SessionLocal()

        try:

            data = get_invoice_print_data(
                db, self.invoice.invoice_number
            )

            info = get_clinic_info(db)

            document_service.invoice_pdf(info, data, filename)

            QMessageBox.information(
                self, "Success", f"PDF saved as\n{filename}"
            )

            QDesktopServices.openUrl(QUrl.fromLocalFile(filename))

        except Exception as e:

            QMessageBox.critical(self, "Error", str(e))

        finally:

            db.close()
