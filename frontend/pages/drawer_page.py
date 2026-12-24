from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services import document_service
from backend.services.clinic_info_service import get_clinic_info
from backend.services.doctor_finance_service import (
    add_adjustment,
    all_doctor_balances,
)
from backend.services.drawer_service import (
    get_drawer,
    get_handover_print_data,
    hand_over,
    list_handovers,
    pay_doctor,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.stat_card import StatCard
from frontend.widgets.theme import DANGER, SUCCESS
from frontend.windows.doctor_rates_window import DoctorRatesWindow
from frontend.windows.doctor_statement_window import DoctorStatementWindow
from frontend.windows.print_documents import (
    ask_save_path,
    open_file,
    safe_file_name,
)


class HandoverDialog(QDialog):

    """The person handing the drawer over proves who they are."""

    def __init__(self, parent, net):
        super().__init__(parent)

        self.setWindowTitle("Hand Over the Drawer")
        self.setMinimumWidth(400)

        self.values = None

        layout = QVBoxLayout(self)

        info = QLabel(
            f"Hand over {net:,.2f} EGP to the safe.\n"
            "The person handing it over enters their own username and "
            "password."
        )
        info.setWordWrap(True)
        layout.addWidget(info)

        form = QFormLayout()

        self.user_input = QLineEdit()
        form.addRow("Username", self.user_input)

        self.password_input = QLineEdit()
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Password", self.password_input)

        self.note_input = QLineEdit()
        self.note_input.setPlaceholderText("Optional")
        form.addRow("Note", self.note_input)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.user_input.setFocus()

    def _accept(self):

        if not self.user_input.text().strip() or not self.password_input.text():
            QMessageBox.warning(
                self, "Hand over", "Enter the username and the password."
            )
            return

        self.values = (
            self.user_input.text(),
            self.password_input.text(),
            self.note_input.text(),
        )

        self.accept()


class DrawerPage(QWidget):

    """Cash in the reception drawer, doctors' accounts, and handovers."""

    def __init__(self):
        super().__init__()

        self.windows = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        header = QHBoxLayout()

        title = QLabel("Cash Drawer")
        title.setObjectName("page_title")
        header.addWidget(title)
        header.addStretch()

        self.handover_button = QPushButton("Hand Over to Safe")
        self.handover_button.clicked.connect(self.do_handover)
        self.handover_button.setVisible(can("drawer.handover"))
        header.addWidget(self.handover_button)

        layout.addLayout(header)

        cards = QHBoxLayout()
        cards.setSpacing(12)

        self.cards = {}

        for key, label, icon in (
            ("collected", "Cash Collected", "💵"),
            ("paid", "Paid to Doctors", "🩺"),
            ("net", "In the Drawer", "🗄"),
        ):
            card = StatCard(label, "0.00", icon)
            self.cards[key] = card
            cards.addWidget(card)

        layout.addLayout(cards)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        # ---------- cash in the drawer ----------

        cash = QWidget()
        cash_layout = QVBoxLayout(cash)

        self.cash_table = DataTable(
            ["Time", "Receipt", "Invoice", "Patient", "Amount", "Cashier"]
        )
        cash_layout.addWidget(self.cash_table)

        self.payout_label = QLabel("")
        self.payout_label.setObjectName("secondary_text")
        self.payout_label.setWordWrap(True)
        cash_layout.addWidget(self.payout_label)

        self.tabs.addTab(cash, "In the Drawer")

        # ---------- doctors ----------

        doctors = QWidget()
        doctors_layout = QVBoxLayout(doctors)

        self.doctor_table = DataTable(
            ["Doctor", "Earned", "Paid", "Balance Owed"]
        )
        doctors_layout.addWidget(self.doctor_table)

        row = QHBoxLayout()

        self.pay_button = QPushButton("Pay Doctor from Drawer")
        self.pay_button.clicked.connect(self.pay_selected_doctor)
        self.pay_button.setVisible(can("drawer.pay_doctor"))
        row.addWidget(self.pay_button)

        statement = QPushButton("Statement")
        statement.clicked.connect(self.show_statement)
        row.addWidget(statement)

        self.adjust_button = QPushButton("Add / Take Amount")
        self.adjust_button.clicked.connect(self.adjust_selected_doctor)
        self.adjust_button.setVisible(can("doctors.adjust"))
        row.addWidget(self.adjust_button)

        self.rates_button = QPushButton("Percentages and Packages")
        self.rates_button.clicked.connect(self.show_rates)
        self.rates_button.setVisible(can("doctors.rates"))
        row.addWidget(self.rates_button)

        row.addStretch()
        doctors_layout.addLayout(row)

        self.tabs.addTab(doctors, "Doctors")

        # ---------- past handovers ----------

        history = QWidget()
        history_layout = QVBoxLayout(history)

        self.history_table = DataTable(
            ["No.", "Date", "By", "Collected", "Doctors", "Handed Over",
             "Note"]
        )
        history_layout.addWidget(self.history_table)

        row = QHBoxLayout()
        print_button = QPushButton("Print Receipt")
        print_button.clicked.connect(self.print_handover)
        row.addWidget(print_button)
        row.addStretch()
        history_layout.addLayout(row)

        self.tabs.addTab(history, "Handovers")

        self.refresh()

    # ==================================================

    def refresh(self, *_):

        db = SessionLocal()

        try:
            drawer = get_drawer(db)
            doctors = all_doctor_balances(db)
            handovers = list_handovers(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Cash Drawer", str(error))
            return
        finally:
            db.close()

        self.cards["collected"].set_value(f"{drawer['collected']:,.2f}")
        self.cards["paid"].set_value(f"{drawer['paid']:,.2f}")
        self.cards["net"].set_value(f"{drawer['net']:,.2f}")

        self.handover_button.setEnabled(drawer["net"] > 0)

        self.cash_table.fill([
            [
                f"{p['paid_at'].astimezone():%d/%m %H:%M}"
                if p["paid_at"] else "",
                p["receipt"], p["invoice"], p["patient"],
                SortableItem(f"{p['amount']:,.2f}", float(p["amount"])),
                p["by"],
            ]
            for p in drawer["payments"]
        ])

        self.payout_label.setText(
            "Paid to doctors: " + ", ".join(
                f"{o['doctor']} {o['amount']:,.2f}"
                for o in drawer["payouts"]
            ) if drawer["payouts"] else ""
        )

        self.doctor_table.fill(
            [
                [
                    d["name"],
                    SortableItem(f"{d['earned']:,.2f}", float(d["earned"])),
                    SortableItem(f"{d['paid']:,.2f}", float(d["paid"])),
                    SortableItem(f"{d['owed']:,.2f}", float(d["owed"])),
                ]
                for d in doctors
            ],
            ids=[d["doctor_id"] for d in doctors],
        )

        self.history_table.fill(
            [
                [
                    SortableItem(str(h.id), h.id),
                    f"{h.created_at.astimezone():%d/%m/%Y %H:%M}"
                    if h.created_at else "",
                    h.full_name or h.username,
                    SortableItem(f"{h.collected:,.2f}", float(h.collected)),
                    SortableItem(f"{h.doctors_paid:,.2f}",
                                 float(h.doctors_paid)),
                    SortableItem(f"{h.net:,.2f}", float(h.net)),
                    h.note or "",
                ]
                for h in handovers
            ],
            ids=[h.id for h in handovers],
        )

    def _selected_doctor(self):

        doctor_id = self.doctor_table.selected_id()

        if doctor_id is None:
            QMessageBox.information(
                self, "Doctors", "Please select a doctor first."
            )
            return None, ""

        return doctor_id, self.doctor_table.selected_text(0)

    # ==================================================

    def pay_selected_doctor(self):

        doctor_id, name = self._selected_doctor()

        if doctor_id is None:
            return

        amount, ok = QInputDialog.getText(
            self, "Pay Doctor", f"Amount to pay {name} from the drawer:"
        )

        if not ok:
            return

        db = SessionLocal()

        try:
            pay_doctor(db, doctor_id, amount)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Pay Doctor", str(error))
            return
        finally:
            db.close()

        self.refresh()

    def show_statement(self):

        doctor_id, name = self._selected_doctor()

        if doctor_id is None:
            return

        window = DoctorStatementWindow(doctor_id, name)
        self.windows.append(window)
        window.show()

    def adjust_selected_doctor(self):

        doctor_id, name = self._selected_doctor()

        if doctor_id is None:
            return

        amount, ok = QInputDialog.getText(
            self, "Add / Take Amount",
            f"Amount for {name} (use - to take away, for example -200):"
        )

        if not ok:
            return

        note, ok = QInputDialog.getText(
            self, "Add / Take Amount", "What is it for?"
        )

        if not ok:
            return

        db = SessionLocal()

        try:
            add_adjustment(db, doctor_id, amount, note)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Doctors", str(error))
            return
        finally:
            db.close()

        self.refresh()

    def show_rates(self):

        window = DoctorRatesWindow()
        self.windows.append(window)
        window.show()

    def do_handover(self):

        db = SessionLocal()

        try:
            net = get_drawer(db)["net"]
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Cash Drawer", str(error))
            return
        finally:
            db.close()

        dialog = HandoverDialog(self, net)

        if dialog.exec() != HandoverDialog.DialogCode.Accepted:
            return

        username, password, note = dialog.values

        db = SessionLocal()

        try:
            handover = hand_over(db, username, password, note)
            handover_id = handover.id
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Hand over", str(error))
            return
        finally:
            db.close()

        self.refresh()

        self._print(handover_id)

    def print_handover(self):

        handover_id = self.history_table.selected_id()

        if handover_id is None:
            QMessageBox.information(
                self, "Handovers", "Please select a handover first."
            )
            return

        self._print(handover_id)

    def _print(self, handover_id):

        db = SessionLocal()

        try:
            data = get_handover_print_data(db, handover_id)
            info = get_clinic_info(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, "Handover", str(error))
            return
        finally:
            db.close()

        path = ask_save_path(
            self, safe_file_name(f"Handover {data['number']}") + ".pdf"
        )

        if not path:
            return

        try:
            document_service.handover_pdf(info, data, path)
        except Exception as error:
            QMessageBox.warning(
                self, "Handover", f"Could not make the PDF:\n{error}"
            )
            return

        open_file(path)
