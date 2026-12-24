from datetime import date

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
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
from backend.services.accounts_service import (
    ACCOUNT_METHODS,
    add_employee,
    add_expense,
    check_in,
    check_out,
    day_journal,
    delete_expense,
    expense_categories,
    get_opening,
    list_attendance,
    list_employees,
    list_expenses,
    monthly_report,
    pay_salary,
    set_opening,
    update_employee,
    who_is_in,
)
from backend.services.clinic_info_service import get_clinic_info
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.pages.claims_widget import ClaimsWidget
from frontend.pages.contracts_widget import ContractsWidget
from frontend.widgets.stat_card import StatCard
from frontend.windows.print_documents import (
    ask_save_path,
    open_file,
    safe_file_name,
)


def _fmt(value):

    return f"{value:,.2f}"


def _month_text(edit):

    return edit.date().toString("yyyy-MM")


def _month_edit():

    edit = QDateEdit(QDate.currentDate())
    edit.setDisplayFormat("yyyy-MM")
    edit.setCalendarPopup(True)

    return edit


class _FormDialog(QDialog):

    """A small form: title, [(label, widget)], OK/Cancel."""

    def __init__(self, parent, title, rows, note=""):
        super().__init__(parent)

        self.setWindowTitle(title)
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)

        if note:
            label = QLabel(note)
            label.setWordWrap(True)
            label.setObjectName("secondary_text")
            layout.addWidget(label)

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


def _method_combo():

    combo = QComboBox()

    for method in ACCOUNT_METHODS:
        combo.addItem(method, method)

    return combo


class AccountsPage(QWidget):

    """Daily journal, expenses, payroll, attendance and monthly results."""

    def __init__(self):
        super().__init__()

        self.manage = can("accounts.manage")
        self.journal_data = None
        self.report_data = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        title = QLabel("Accounts")
        title.setObjectName("page_title")
        layout.addWidget(title)

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        self._build_journal()
        self._build_expenses()
        self._build_payroll()
        self._build_attendance()
        self._build_monthly()

        if can("claims.manage"):
            self.claims_widget = ClaimsWidget()
            self.tabs.addTab(self.claims_widget, "Claims")

        if can("contracts.manage"):
            self.contracts_widget = ContractsWidget()
            self.tabs.addTab(self.contracts_widget, "Contracts")

        self.refresh()

    # ==================================================
    # tabs
    # ==================================================

    def _build_journal(self):

        page = QWidget()
        layout = QVBoxLayout(page)

        bar = QHBoxLayout()

        bar.addWidget(QLabel("Day"))

        self.journal_date = QDateEdit(QDate.currentDate())
        self.journal_date.setCalendarPopup(True)
        self.journal_date.dateChanged.connect(self.load_journal)
        bar.addWidget(self.journal_date)

        bar.addStretch()

        self.opening_button = QPushButton("Opening Balances...")
        self.opening_button.clicked.connect(self.edit_opening)
        self.opening_button.setVisible(self.manage)
        bar.addWidget(self.opening_button)

        pdf = QPushButton("Save as PDF")
        pdf.clicked.connect(self.journal_pdf)
        bar.addWidget(pdf)

        layout.addLayout(bar)

        cards = QHBoxLayout()

        self.journal_cards = {}

        for key, label, icon in (
            ("close_cash", "Cash in Hand (end of day)", "💵"),
            ("close_bank", "Bank (end of day)", "🏦"),
            ("in_total", "Money In Today", "⬇"),
            ("out_total", "Money Out Today", "⬆"),
            ("invoiced", "Invoiced Today", "🧾"),
        ):
            card = StatCard(label, "0.00", icon)
            self.journal_cards[key] = card
            cards.addWidget(card)

        layout.addLayout(cards)

        self.journal_note = QLabel("")
        self.journal_note.setObjectName("secondary_text")
        layout.addWidget(self.journal_note)

        self.journal_table = DataTable(
            ["Time", "In/Out", "Method", "Amount", "Category", "Details"]
        )
        layout.addWidget(self.journal_table, 1)

        self.tabs.addTab(page, "Daily Journal")

    def _build_expenses(self):

        page = QWidget()
        layout = QVBoxLayout(page)

        bar = QHBoxLayout()

        bar.addWidget(QLabel("Month"))

        self.expense_month = _month_edit()
        self.expense_month.dateChanged.connect(self.load_expenses)
        bar.addWidget(self.expense_month)

        bar.addStretch()

        self.expense_total = QLabel("")
        self.expense_total.setObjectName("page_title")
        bar.addWidget(self.expense_total)

        layout.addLayout(bar)

        self.expense_table = DataTable(
            ["Date", "Category", "Amount", "Method", "Note", "By"]
        )
        layout.addWidget(self.expense_table, 1)

        row = QHBoxLayout()

        add = QPushButton("＋ Add Expense")
        add.clicked.connect(self.new_expense)
        add.setVisible(self.manage)
        row.addWidget(add)

        delete = QPushButton("Delete Selected")
        delete.clicked.connect(self.remove_expense)
        delete.setVisible(self.manage)
        row.addWidget(delete)

        row.addStretch()
        layout.addLayout(row)

        self.tabs.addTab(page, "Expenses")

    def _build_payroll(self):

        page = QWidget()
        layout = QVBoxLayout(page)

        bar = QHBoxLayout()

        bar.addWidget(QLabel("Month"))

        self.payroll_month = _month_edit()
        self.payroll_month.dateChanged.connect(self.load_payroll)
        bar.addWidget(self.payroll_month)

        bar.addStretch()
        layout.addLayout(bar)

        self.payroll_table = DataTable(
            ["Employee", "Job", "Salary", "Active", "Paid This Month",
             "Paid On"]
        )
        layout.addWidget(self.payroll_table, 1)

        row = QHBoxLayout()

        for text, handler in (
            ("＋ Add Employee", self.new_employee),
            ("Edit Employee", self.edit_employee),
            ("Pay Salary", self.pay_employee),
        ):
            button = QPushButton(text)
            button.clicked.connect(handler)
            button.setVisible(self.manage)
            row.addWidget(button)

        row.addStretch()
        layout.addLayout(row)

        self.tabs.addTab(page, "Payroll")

    def _build_attendance(self):

        page = QWidget()
        layout = QVBoxLayout(page)

        bar = QHBoxLayout()

        self.attendance_employee = QComboBox()
        bar.addWidget(self.attendance_employee)

        in_button = QPushButton("Check In")
        in_button.clicked.connect(lambda: self.punch(check_in))
        in_button.setVisible(can("attendance.record"))
        bar.addWidget(in_button)

        out_button = QPushButton("Check Out")
        out_button.clicked.connect(lambda: self.punch(check_out))
        out_button.setVisible(can("attendance.record"))
        bar.addWidget(out_button)

        bar.addStretch()

        today = QDate.currentDate()

        bar.addWidget(QLabel("From"))
        self.att_from = QDateEdit(QDate(today.year(), today.month(), 1))
        self.att_from.setCalendarPopup(True)
        self.att_from.dateChanged.connect(self.load_attendance)
        bar.addWidget(self.att_from)

        bar.addWidget(QLabel("To"))
        self.att_to = QDateEdit(today)
        self.att_to.setCalendarPopup(True)
        self.att_to.dateChanged.connect(self.load_attendance)
        bar.addWidget(self.att_to)

        layout.addLayout(bar)

        self.in_now = QLabel("")
        self.in_now.setObjectName("secondary_text")
        self.in_now.setWordWrap(True)
        layout.addWidget(self.in_now)

        self.attendance_table = DataTable(
            ["Employee", "Check In", "Check Out", "Hours"]
        )
        layout.addWidget(self.attendance_table, 1)

        self.tabs.addTab(page, "Attendance")

    def _build_monthly(self):

        page = QWidget()
        layout = QVBoxLayout(page)

        bar = QHBoxLayout()

        bar.addWidget(QLabel("Month"))

        self.report_month = _month_edit()
        self.report_month.dateChanged.connect(self.load_monthly)
        bar.addWidget(self.report_month)

        bar.addStretch()

        pdf = QPushButton("Save as PDF")
        pdf.clicked.connect(self.monthly_pdf)
        bar.addWidget(pdf)

        layout.addLayout(bar)

        cards = QHBoxLayout()

        self.report_cards = {}

        for key, label, icon in (
            ("revenue", "Revenue", "📈"),
            ("costs", "Costs", "📉"),
            ("net", "Net Result", "⚖"),
            ("receivable", "Unpaid Invoices", "🧾"),
        ):
            card = StatCard(label, "0.00", icon)
            self.report_cards[key] = card
            cards.addWidget(card)

        layout.addLayout(cards)

        self.report_table = DataTable(["Item", "Amount (EGP)"])
        layout.addWidget(self.report_table, 1)

        self.report_note = QLabel(
            "Revenue is what was invoiced in the month, after discounts. "
            "Doctor shares count only the money collected. The cost of "
            "materials is estimated from what the stock cost."
        )
        self.report_note.setWordWrap(True)
        self.report_note.setObjectName("secondary_text")
        layout.addWidget(self.report_note)

        self.tabs.addTab(page, "Monthly Results")

    # ==================================================
    # loading
    # ==================================================

    def refresh(self, *_):

        self.load_journal()
        self.load_expenses()
        self.load_payroll()
        self.load_attendance()
        self.load_monthly()

        if hasattr(self, "claims_widget"):
            self.claims_widget.refresh()

    def _run(self, title, work):

        db = SessionLocal()

        try:
            return work(db)
        except Exception as error:
            db.rollback()
            QMessageBox.warning(self, title, str(error))
            return None
        finally:
            db.close()

    def load_journal(self, *_):

        day = self.journal_date.date().toPyDate()

        data = self._run("Journal", lambda db: day_journal(db, day))

        if data is None:
            return

        self.journal_data = data

        cards = self.journal_cards
        cards["close_cash"].set_value(_fmt(data["close_cash"]))
        cards["close_bank"].set_value(_fmt(data["close_bank"]))
        cards["in_total"].set_value(_fmt(data["in_cash"] + data["in_bank"]))
        cards["out_total"].set_value(
            _fmt(data["out_cash"] + data["out_bank"]))
        cards["invoiced"].set_value(_fmt(data["invoiced"]))

        self.journal_note.setText(
            f"Start of day:  cash {_fmt(data['open_cash'])}   "
            f"bank {_fmt(data['open_bank'])}"
        )

        self.journal_table.fill([
            [
                f"{r['when'].astimezone():%H:%M}",
                "In" if r["direction"] == "in" else "Out",
                r["method"],
                SortableItem(_fmt(r["amount"]), float(r["amount"])),
                r["category"], r["description"],
            ]
            for r in data["rows"]
        ])

    def load_expenses(self, *_):

        month = _month_text(self.expense_month)

        rows = self._run(
            "Expenses",
            lambda db: [
                (e.id, e.spent_on, e.category, e.amount, e.method,
                 e.note or "", e.created_by or "")
                for e in list_expenses(db, month)
            ],
        )

        if rows is None:
            return

        self.expense_table.fill(
            [
                [f"{r[1]:%d/%m/%Y}", r[2],
                 SortableItem(_fmt(r[3]), float(r[3])), r[4], r[5], r[6]]
                for r in rows
            ],
            ids=[r[0] for r in rows],
        )

        self.expense_total.setText(
            f"Total: {_fmt(sum(r[3] for r in rows))} EGP"
        )

    def load_payroll(self, *_):

        month = _month_text(self.payroll_month)

        rows = self._run("Payroll", lambda db: list_employees(db, month))

        if rows is None:
            return

        self.payroll_table.fill(
            [
                [
                    e["name"], e["job"],
                    SortableItem(_fmt(e["salary"]), float(e["salary"])),
                    "Yes" if e["active"] else "No",
                    _fmt(e["paid_amount"])
                    if e["paid_amount"] is not None else "-",
                    f"{e['paid_on']:%d/%m/%Y}" if e["paid_on"] else "",
                ]
                for e in rows
            ],
            ids=[e["id"] for e in rows],
        )

        self.employees = rows

        self.attendance_employee.clear()

        for e in rows:
            if e["active"]:
                self.attendance_employee.addItem(e["name"], e["id"])

    def load_attendance(self, *_):

        d1 = self.att_from.date().toPyDate()
        d2 = self.att_to.date().toPyDate()

        def work(db):
            return list_attendance(db, d1, d2), who_is_in(db)

        result = self._run("Attendance", work)

        if result is None:
            return

        rows, inside = result

        self.in_now.setText(
            "Here now: " + (", ".join(inside) if inside else "nobody")
        )

        self.attendance_table.fill([
            [
                r["employee"],
                f"{r['check_in'].astimezone():%d/%m/%Y %H:%M}",
                f"{r['check_out'].astimezone():%d/%m/%Y %H:%M}"
                if r["check_out"] else "-",
                SortableItem(
                    f"{r['hours']:.2f}" if r["hours"] is not None else "-",
                    r["hours"] or 0),
            ]
            for r in rows
        ])

    def load_monthly(self, *_):

        month = _month_text(self.report_month)

        data = self._run("Monthly results", lambda db: monthly_report(db, month))

        if data is None:
            return

        self.report_data = data

        for key in ("revenue", "costs", "net", "receivable"):
            self.report_cards[key].set_value(_fmt(data[key]))

        rows = []

        def add(text, value=None):
            rows.append([text, "" if value is None else _fmt(value)])

        add("REVENUE")

        for category, amount in data["services"].items():
            add(f"   Services: {category}", amount)

        add("   Materials sold", data["materials"])
        add("   Other items", data["other"])
        add("   Discounts", data["discounts"])
        add("Total revenue", data["revenue"])
        add("")
        add("COSTS")
        add("   Cost of materials (estimate)", data["material_cost"])

        for category, amount in data["expenses"].items():
            add(f"   Expense: {category}", amount)

        add("   Salaries", data["salaries"])

        for doctor in data["doctors"]:
            add(f"   Doctor share: {doctor['name']}", doctor["share"])

        add("Total costs", data["costs"])
        add("")
        add("NET RESULT", data["net"])
        add("")
        add("Collected this month", data["collected"])
        add("Paid out this month", data["paid_out"])
        add("Cash in hand now", data["cash_now"])
        add("Bank now", data["bank_now"])
        add(f"Unpaid invoices ({data['receivable_count']})",
            data["receivable"])

        for entry in data["receivables"]:
            add(f"   {entry['name']} ({entry['count']})", entry["balance"])

        self.report_table.fill(rows)

    # ==================================================
    # actions
    # ==================================================

    def edit_opening(self):

        info = self._run("Opening", lambda db: get_opening(db))

        if info is None:
            return

        as_of, cash, bank = info

        date_edit = QDateEdit(
            QDate(as_of.year, as_of.month, as_of.day)
            if as_of else QDate.currentDate()
        )
        date_edit.setCalendarPopup(True)

        cash_input = QLineEdit(f"{cash:.2f}")
        bank_input = QLineEdit(f"{bank:.2f}")

        dialog = _FormDialog(
            self, "Opening Balances",
            [("Balances on", date_edit), ("Cash in hand", cash_input),
             ("Bank", bank_input)],
            "The books count from this day. Enter what was in the cash box "
            "and the bank at the start of that day.",
        )

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        day = date_edit.date().toPyDate()

        self._run(
            "Opening",
            lambda db: set_opening(
                db, day, cash_input.text(), bank_input.text()),
        )

        self.refresh()

    def new_expense(self):

        categories = self._run("Expenses", expense_categories) or []

        date_edit = QDateEdit(QDate.currentDate())
        date_edit.setCalendarPopup(True)

        category = QComboBox()
        category.setEditable(True)
        category.addItems(categories)
        category.setCurrentText("")

        amount = QLineEdit()
        method = _method_combo()
        note = QLineEdit()

        dialog = _FormDialog(
            self, "Add Expense",
            [("Date", date_edit), ("Category *", category),
             ("Amount *", amount), ("Paid from", method), ("Note", note)],
        )

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        day = date_edit.date().toPyDate()

        self._run(
            "Expenses",
            lambda db: add_expense(
                db, day, category.currentText(), amount.text(),
                method.currentData(), note.text()),
        )

        self.refresh()

    def remove_expense(self):

        expense_id = self.expense_table.selected_id()

        if expense_id is None:
            QMessageBox.information(
                self, "Expenses", "Please select an expense first."
            )
            return

        if QMessageBox.question(
            self, "Expenses", "Delete this expense?"
        ) != QMessageBox.StandardButton.Yes:
            return

        self._run("Expenses", lambda db: delete_expense(db, expense_id))

        self.refresh()

    def _employee_form(self, title, employee=None):

        name = QLineEdit(employee["name"] if employee else "")
        job = QLineEdit(employee["job"] if employee else "")
        salary = QLineEdit(f"{employee['salary']:.2f}" if employee else "")
        active = QCheckBox("Active")
        active.setChecked(employee["active"] if employee else True)

        rows = [("Name *", name), ("Job", job), ("Monthly salary", salary)]

        if employee:
            rows.append(("", active))

        dialog = _FormDialog(self, title, rows)

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None

        return name.text(), job.text(), salary.text(), active.isChecked()

    def new_employee(self):

        values = self._employee_form("Add Employee")

        if not values:
            return

        self._run("Payroll", lambda db: add_employee(db, *values[:3]))

        self.refresh()

    def _selected_employee(self):

        employee_id = self.payroll_table.selected_id()

        employee = next(
            (e for e in getattr(self, "employees", [])
             if e["id"] == employee_id), None
        )

        if employee is None:
            QMessageBox.information(
                self, "Payroll", "Please select an employee first."
            )

        return employee

    def edit_employee(self):

        employee = self._selected_employee()

        if not employee:
            return

        values = self._employee_form("Edit Employee", employee)

        if not values:
            return

        self._run(
            "Payroll",
            lambda db: update_employee(db, employee["id"], *values),
        )

        self.refresh()

    def pay_employee(self):

        employee = self._selected_employee()

        if not employee:
            return

        month = _month_text(self.payroll_month)

        bonus = QLineEdit("0")
        deductions = QLineEdit("0")
        method = _method_combo()

        dialog = _FormDialog(
            self, f"Pay Salary - {employee['name']}",
            [("Bonus", bonus), ("Deductions", deductions),
             ("Paid from", method)],
            f"Month {month}. Salary {_fmt(employee['salary'])} EGP.",
        )

        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        self._run(
            "Payroll",
            lambda db: pay_salary(
                db, employee["id"], month, bonus.text(), deductions.text(),
                method.currentData()),
        )

        self.refresh()

    def punch(self, action):

        employee_id = self.attendance_employee.currentData()

        if employee_id is None:
            return

        self._run("Attendance", lambda db: action(db, employee_id))

        self.load_attendance()

    # ==================================================
    # PDFs
    # ==================================================

    def _save_pdf(self, name, make):

        path = ask_save_path(self, safe_file_name(name) + ".pdf")

        if not path:
            return

        db = SessionLocal()

        try:
            make(get_clinic_info(db), path)
        except Exception as error:
            QMessageBox.warning(self, "PDF", str(error))
            return
        finally:
            db.close()

        open_file(path)

    def journal_pdf(self):

        if self.journal_data:
            data = self.journal_data

            self._save_pdf(
                f"Journal {data['date']:%Y-%m-%d}",
                lambda info, path: document_service.journal_pdf(
                    info, data, path),
            )

    def monthly_pdf(self):

        if self.report_data:
            data = self.report_data

            self._save_pdf(
                f"Monthly results {data['month']}",
                lambda info, path: document_service.monthly_pdf(
                    info, data, path),
            )
