"""
Accounts: the daily treasury journal, expenses, salaries, attendance and
the monthly profit and loss.

The journal is not a second copy of the money. It is built from the
records that already exist:
  money in   - payments received (cash, card, Instapay, wallet, transfer)
  money out  - refunds, expenses, salaries, doctors paid from the drawer
"Cash" is cash in hand (drawer + safe). Everything else is "Bank".
"""

import calendar
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func

from backend.database.concurrency import lock
from backend.database.transaction import db_write
from backend.models.accounts import (
    AccountOpening,
    Attendance,
    Employee,
    Expense,
    SalaryPayment,
)
from backend.models.billing import Billing
from backend.models.billing_item import BillingItem
from backend.models.doctor import Doctor
from backend.models.doctor_finance import DoctorPayout
from backend.models.inventory_batch import InventoryBatch
from backend.models.payment import Payment
from backend.models.service_price import ServicePrice
from backend.security.authorization import require_permission, requires
from backend.security.session import get_current_user
from backend.services.audit_service import log_action
from backend.services.contract_service import receivables
from backend.services.doctor_finance_service import doctor_lines

ZERO = Decimal("0.00")

ACCOUNT_METHODS = ("Cash", "Bank")

DEFAULT_CATEGORIES = (
    "Rent", "Electricity", "Water", "Maintenance", "Cleaning",
    "Petty cash", "Supplier payment", "Other",
)


def _money(value):

    return Decimal(str(value or 0)).quantize(Decimal("0.01"))


def _amount(value, what="The amount"):

    try:
        number = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        raise Exception(f"{what} must be a number.")

    if not number.is_finite():
        raise Exception(f"{what} must be a number.")

    return _money(number)


def _who():

    return getattr(get_current_user(), "username", None)


def _bounds(d1, d2):

    start = datetime.combine(d1, time.min).astimezone()
    end = datetime.combine(d2, time.min).astimezone() + timedelta(days=1)

    return start, end


def _method(value):

    if value not in ACCOUNT_METHODS:
        raise Exception("Choose Cash or Bank.")

    return value


def month_range(month):

    """'2026-12' -> (first day, last day)."""

    try:
        year, number = (int(part) for part in str(month).split("-"))
        last = calendar.monthrange(year, number)[1]

        return date(year, number, 1), date(year, number, last)

    except (ValueError, TypeError, calendar.IllegalMonthError):
        raise Exception("The month must look like 2026-12.")


# ----------------------------------------------------------
# Opening balances
# ----------------------------------------------------------

def get_opening(db):

    require_permission("accounts")

    row = db.get(AccountOpening, 1)

    if not row:
        return None, ZERO, ZERO

    return row.as_of, _money(row.cash), _money(row.bank)


@requires("accounts.manage")
@db_write
def set_opening(db, as_of, cash, bank):

    """The books count from this day with these balances."""

    if not isinstance(as_of, date):
        raise Exception("Choose the date the balances are for.")

    cash = _amount(cash, "The cash balance")
    bank = _amount(bank, "The bank balance")

    row = db.get(AccountOpening, 1)

    if not row:
        row = AccountOpening(id=1)
        db.add(row)

    row.as_of = as_of
    row.cash = cash
    row.bank = bank

    log_action(
        db, "ACCOUNT_OPENING_SET", "accounts", 1,
        f"{as_of}: cash {cash}, bank {bank}"
    )

    db.commit()


# ----------------------------------------------------------
# The journal
# ----------------------------------------------------------

def _movements(db, d1, d2):

    """
    Every movement of money between two days, oldest first.
    {when, direction in/out, method Cash/Bank, amount (>0), category,
     description}
    """

    start, end = _bounds(d1, d2)

    rows = []

    for payment, invoice in (
        db.query(Payment, Billing)
        .join(Billing, Billing.id == Payment.billing_id)
        .filter(Payment.paid_at >= start, Payment.paid_at < end)
        .all()
    ):
        amount = _money(payment.amount)

        rows.append({
            "when": payment.paid_at,
            "direction": "in" if amount >= 0 else "out",
            "method": "Cash" if payment.method == "Cash" else "Bank",
            "amount": abs(amount),
            "category": "Patient payment" if amount >= 0 else "Refund",
            "description": f"{payment.receipt_number} / "
                           f"{invoice.invoice_number}",
        })

    for payout, doctor in (
        db.query(DoctorPayout, Doctor)
        .join(Doctor, Doctor.id == DoctorPayout.doctor_id)
        .filter(DoctorPayout.paid_at >= start, DoctorPayout.paid_at < end)
        .all()
    ):
        rows.append({
            "when": payout.paid_at,
            "direction": "out",
            "method": "Cash",
            "amount": _money(payout.amount),
            "category": "Doctor payout",
            "description": f"Dr. {doctor.first_name} {doctor.last_name}",
        })

    for expense in (
        db.query(Expense)
        .filter(Expense.spent_on >= d1, Expense.spent_on <= d2).all()
    ):
        rows.append({
            "when": expense.created_at
            or datetime.combine(expense.spent_on, time.min).astimezone(),
            "day": expense.spent_on,
            "direction": "out",
            "method": expense.method,
            "amount": _money(expense.amount),
            "category": "Expense",
            "description": f"{expense.category} {expense.note or ''}".strip(),
        })

    for salary, employee in (
        db.query(SalaryPayment, Employee)
        .join(Employee, Employee.id == SalaryPayment.employee_id)
        .filter(SalaryPayment.paid_on >= d1, SalaryPayment.paid_on <= d2)
        .all()
    ):
        rows.append({
            "when": salary.created_at
            or datetime.combine(salary.paid_on, time.min).astimezone(),
            "day": salary.paid_on,
            "direction": "out",
            "method": salary.method,
            "amount": _money(salary.amount),
            "category": "Salary",
            "description": f"{employee.name} - {salary.month}",
        })

    for row in rows:
        row.setdefault("day", row["when"].astimezone().date())

    # a record dated one day but made on another belongs to its own date
    rows = [r for r in rows if d1 <= r["day"] <= d2]

    rows.sort(key=lambda r: (r["day"], r["when"]))

    return rows


def _net(rows, method):

    return sum(
        (r["amount"] if r["direction"] == "in" else -r["amount"]
         for r in rows if r["method"] == method),
        ZERO,
    )


def balances_before(db, day):

    """(cash, bank) at the start of a day."""

    as_of, cash, bank = get_opening(db)

    if as_of is None:
        # no opening balance set: count everything from the beginning
        as_of = date(2000, 1, 1)

    if as_of > day:
        return ZERO, ZERO

    if as_of == day:
        return cash, bank

    rows = _movements(db, as_of, day - timedelta(days=1))

    return cash + _net(rows, "Cash"), bank + _net(rows, "Bank")


def day_journal(db, day):

    require_permission("accounts")

    rows = _movements(db, day, day)

    open_cash, open_bank = balances_before(db, day)

    def total(direction, method):
        return sum(
            (r["amount"] for r in rows
             if r["direction"] == direction and r["method"] == method),
            ZERO,
        )

    start, end = _bounds(day, day)

    invoiced = (
        db.query(func.coalesce(func.sum(Billing.total_amount), 0))
        .filter(Billing.created_at >= start, Billing.created_at < end)
        .scalar()
    )

    by_category = {}

    for r in rows:
        key = (r["category"], r["direction"])
        by_category[key] = by_category.get(key, ZERO) + r["amount"]

    journal = {
        "date": day,
        "rows": rows,
        "open_cash": open_cash,
        "open_bank": open_bank,
        "in_cash": total("in", "Cash"),
        "in_bank": total("in", "Bank"),
        "out_cash": total("out", "Cash"),
        "out_bank": total("out", "Bank"),
        "invoiced": _money(invoiced),
        "by_category": by_category,
    }

    journal["close_cash"] = (
        open_cash + journal["in_cash"] - journal["out_cash"]
    )
    journal["close_bank"] = (
        open_bank + journal["in_bank"] - journal["out_bank"]
    )

    return journal


def current_balances(db):

    """(cash, bank) right now, counting everything up to today."""

    require_permission("accounts")

    journal = day_journal(db, date.today())

    return journal["close_cash"], journal["close_bank"]


# ----------------------------------------------------------
# Expenses
# ----------------------------------------------------------

@requires("accounts.manage")
@db_write
def add_expense(db, spent_on, category, amount, method="Cash", note=""):

    category = (category or "").strip()

    if not category:
        raise Exception("Write what the money was spent on.")

    amount = _amount(amount)

    if amount <= 0 or amount > Decimal("99999999"):
        raise Exception("The amount must be more than 0.")

    if not isinstance(spent_on, date):
        raise Exception("Choose the date.")

    expense = Expense(
        spent_on=spent_on, category=category[:60], amount=amount,
        method=_method(method), note=(note or "").strip()[:200] or None,
        created_by=_who(),
    )

    db.add(expense)
    db.flush()

    log_action(
        db, "EXPENSE_ADDED", "expense", expense.id,
        f"{category}: {amount} ({method})"
    )

    db.commit()
    db.refresh(expense)

    return expense


@requires("accounts.manage")
@db_write
def delete_expense(db, expense_id):

    expense = db.get(Expense, expense_id)

    if not expense:
        raise Exception("This expense no longer exists.")

    log_action(
        db, "EXPENSE_DELETED", "expense", expense_id,
        f"{expense.category}: {expense.amount} on {expense.spent_on}"
    )

    db.delete(expense)
    db.commit()


def list_expenses(db, month):

    require_permission("accounts")

    d1, d2 = month_range(month)

    return (
        db.query(Expense)
        .filter(Expense.spent_on >= d1, Expense.spent_on <= d2)
        .order_by(Expense.spent_on.desc(), Expense.id.desc())
        .all()
    )


def expense_categories(db):

    used = [
        row[0] for row in
        db.query(Expense.category).distinct().order_by(Expense.category)
    ]

    return used + [c for c in DEFAULT_CATEGORIES if c not in used]


# ----------------------------------------------------------
# Employees and salaries
# ----------------------------------------------------------

@requires("accounts.manage")
@db_write
def add_employee(db, name, job, salary):

    name = (name or "").strip()

    if not name:
        raise Exception("Enter the employee's name.")

    salary = _amount(salary, "The salary")

    if salary < 0:
        raise Exception("The salary cannot be negative.")

    employee = Employee(
        name=name[:100], job=(job or "").strip()[:60] or None,
        salary=salary, active=True,
    )

    db.add(employee)
    db.flush()

    log_action(db, "EMPLOYEE_ADDED", "employee", employee.id, name)

    db.commit()
    db.refresh(employee)

    return employee


@requires("accounts.manage")
@db_write
def update_employee(db, employee_id, name, job, salary, active):

    employee = db.get(Employee, employee_id)

    if not employee:
        raise Exception("Employee not found.")

    name = (name or "").strip()

    if not name:
        raise Exception("Enter the employee's name.")

    salary = _amount(salary, "The salary")

    if salary < 0:
        raise Exception("The salary cannot be negative.")

    employee.name = name[:100]
    employee.job = (job or "").strip()[:60] or None
    employee.salary = salary
    employee.active = bool(active)

    log_action(
        db, "EMPLOYEE_UPDATED", "employee", employee_id,
        f"{name}: salary {salary}, {'active' if active else 'inactive'}"
    )

    db.commit()


def list_employees(db, month=None):

    """Employees, with what was paid to each for a month."""

    require_permission("accounts")

    paid = {}

    if month:
        paid = {
            p.employee_id: p for p in
            db.query(SalaryPayment).filter(SalaryPayment.month == month).all()
        }

    return [
        {
            "id": e.id, "name": e.name, "job": e.job or "",
            "salary": _money(e.salary), "active": bool(e.active),
            "paid_amount": _money(paid[e.id].amount) if e.id in paid else None,
            "paid_on": paid[e.id].paid_on if e.id in paid else None,
        }
        for e in db.query(Employee).order_by(
            Employee.active.desc(), Employee.name).all()
    ]


@requires("accounts.manage")
@db_write
def pay_salary(db, employee_id, month, bonus=0, deductions=0,
               method="Cash", paid_on=None):

    month_range(month)

    employee = db.get(Employee, employee_id)

    if not employee:
        raise Exception("Employee not found.")

    if not employee.active:
        raise Exception("This employee is not active.")

    lock(db, f"salary-{employee_id}")

    if (
        db.query(SalaryPayment)
        .filter(SalaryPayment.employee_id == employee_id,
                SalaryPayment.month == month).first()
    ):
        raise Exception("This employee was already paid for this month.")

    bonus = _amount(bonus or 0, "The bonus")
    deductions = _amount(deductions or 0, "The deductions")

    if bonus < 0 or deductions < 0:
        raise Exception("Bonus and deductions cannot be negative.")

    net = _money(employee.salary) + bonus - deductions

    if net <= 0:
        raise Exception("The net salary must be more than 0.")

    payment = SalaryPayment(
        employee_id=employee_id, month=month, amount=net, bonus=bonus,
        deductions=deductions, method=_method(method),
        paid_on=paid_on or date.today(), created_by=_who(),
    )

    db.add(payment)
    db.flush()

    log_action(
        db, "SALARY_PAID", "employee", employee_id,
        f"{employee.name} {month}: {net} ({method})"
    )

    db.commit()
    db.refresh(payment)

    return payment


# ----------------------------------------------------------
# Attendance
# ----------------------------------------------------------

def _open_record(db, employee_id):

    return (
        db.query(Attendance)
        .filter(Attendance.employee_id == employee_id,
                Attendance.check_out.is_(None))
        .order_by(Attendance.id.desc()).first()
    )


@requires("attendance.record")
@db_write
def check_in(db, employee_id):

    employee = db.get(Employee, employee_id)

    if not employee or not employee.active:
        raise Exception("Employee not found.")

    lock(db, f"attendance-{employee_id}")

    if _open_record(db, employee_id):
        raise Exception(f"{employee.name} is already checked in.")

    record = Attendance(
        employee_id=employee_id,
        check_in=datetime.now().astimezone(),
    )

    db.add(record)

    log_action(db, "ATTENDANCE_IN", "employee", employee_id, employee.name)

    db.commit()

    return record


@requires("attendance.record")
@db_write
def check_out(db, employee_id):

    employee = db.get(Employee, employee_id)

    if not employee:
        raise Exception("Employee not found.")

    lock(db, f"attendance-{employee_id}")

    record = _open_record(db, employee_id)

    if not record:
        raise Exception(f"{employee.name} is not checked in.")

    record.check_out = datetime.now().astimezone()

    log_action(db, "ATTENDANCE_OUT", "employee", employee_id, employee.name)

    db.commit()

    return record


def list_attendance(db, d1, d2, employee_id=None):

    require_permission("accounts")

    start, end = _bounds(d1, d2)

    query = (
        db.query(Attendance, Employee)
        .join(Employee, Employee.id == Attendance.employee_id)
        .filter(Attendance.check_in >= start, Attendance.check_in < end)
        .order_by(Attendance.check_in.desc())
    )

    if employee_id:
        query = query.filter(Attendance.employee_id == employee_id)

    rows = []

    for record, employee in query.all():

        hours = None

        if record.check_out:
            hours = round(
                (record.check_out - record.check_in).total_seconds() / 3600,
                2,
            )

        rows.append({
            "id": record.id,
            "employee": employee.name,
            "check_in": record.check_in,
            "check_out": record.check_out,
            "hours": hours,
        })

    return rows


def who_is_in(db):

    """Names of the employees checked in right now."""

    require_permission("accounts")

    return [
        e.name for a, e in
        db.query(Attendance, Employee)
        .join(Employee, Employee.id == Attendance.employee_id)
        .filter(Attendance.check_out.is_(None)).all()
    ]


# ----------------------------------------------------------
# Monthly profit and loss
# ----------------------------------------------------------

def _material_cost(db, item_id):

    """Average cost of an item over everything received (an estimate)."""

    row = (
        db.query(
            func.sum(InventoryBatch.unit_cost
                     * InventoryBatch.quantity_received),
            func.sum(InventoryBatch.quantity_received),
        )
        .filter(InventoryBatch.inventory_item_id == item_id,
                InventoryBatch.unit_cost.isnot(None))
        .first()
    )

    if not row or not row[1]:
        return ZERO

    return _money(Decimal(str(row[0])) / Decimal(str(row[1])))


def monthly_report(db, month):

    require_permission("accounts")

    d1, d2 = month_range(month)
    start, end = _bounds(d1, d2)

    invoices = (
        db.query(Billing)
        .filter(Billing.created_at >= start, Billing.created_at < end)
        .all()
    )

    invoice_ids = [i.id for i in invoices]

    categories = {
        s.name: (s.category or "Other") for s in db.query(ServicePrice).all()
    }

    services = {}
    materials = ZERO
    other = ZERO
    discounts = ZERO
    material_cost = ZERO
    costs = {}

    lines = (
        db.query(BillingItem)
        .filter(BillingItem.billing_id.in_(invoice_ids)).all()
        if invoice_ids else []
    )

    for line in lines:

        total = _money(line.total_price)

        if total < 0:
            discounts += total

        elif line.inventory_item_id is not None:
            materials += total

            if line.inventory_item_id not in costs:
                costs[line.inventory_item_id] = _material_cost(
                    db, line.inventory_item_id)

            material_cost += costs[line.inventory_item_id] * (
                line.quantity or 0)

        elif line.description in categories:
            key = categories[line.description]
            services[key] = services.get(key, ZERO) + total

        else:
            other += total

    service_total = sum(services.values(), ZERO)

    revenue = service_total + materials + other + discounts

    expenses = {}

    for category, amount in (
        db.query(Expense.category, func.sum(Expense.amount))
        .filter(Expense.spent_on >= d1, Expense.spent_on <= d2)
        .group_by(Expense.category).all()
    ):
        expenses[category] = _money(amount)

    expense_total = sum(expenses.values(), ZERO)

    salaries = _money(
        db.query(func.coalesce(func.sum(SalaryPayment.amount), 0))
        .filter(SalaryPayment.month == month).scalar()
    )

    doctors = []

    for doctor in db.query(Doctor).order_by(Doctor.first_name).all():

        share = sum(
            (r["earned"] for r in doctor_lines(db, doctor.id, d1, d2)),
            ZERO,
        )

        if share:
            doctors.append({
                "name": f"Dr. {doctor.first_name} {doctor.last_name}",
                "share": share,
            })

    doctor_total = sum((d["share"] for d in doctors), ZERO)

    costs_total = material_cost + expense_total + salaries + doctor_total

    movements = _movements(db, d1, d2)

    unpaid = (
        db.query(Billing)
        .filter(Billing.total_amount > Billing.paid_amount).all()
    )

    receivable = sum(
        (_money(b.total_amount) - _money(b.paid_amount) for b in unpaid),
        ZERO,
    )

    cash_now, bank_now = current_balances(db)

    return {
        "month": month,
        "invoices": len(invoices),
        "services": services,
        "service_total": service_total,
        "materials": materials,
        "other": other,
        "discounts": discounts,
        "revenue": revenue,
        "material_cost": material_cost,
        "expenses": expenses,
        "expense_total": expense_total,
        "salaries": salaries,
        "doctors": doctors,
        "doctor_total": doctor_total,
        "costs": costs_total,
        "net": revenue - costs_total,
        "collected": sum(
            (r["amount"] for r in movements if r["direction"] == "in"),
            ZERO),
        "paid_out": sum(
            (r["amount"] for r in movements if r["direction"] == "out"),
            ZERO),
        "receivable": receivable,
        "receivable_count": len(unpaid),
        "receivables": receivables(db),
        "cash_now": cash_now,
        "bank_now": bank_now,
    }
