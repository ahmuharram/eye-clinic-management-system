from datetime import date, timedelta
from decimal import Decimal

import pytest

from backend.models.billing_item import BillingItem
from backend.models.doctor import Doctor
from backend.models.inventory import InventoryItem
from backend.models.inventory_batch import InventoryBatch
from backend.models.patient import Patient
from backend.models.service_price import ServicePrice
from backend.services.accounts_service import (
    add_employee, add_expense, check_in, check_out, current_balances,
    day_journal, delete_expense, expense_categories, get_opening,
    list_attendance, list_employees, list_expenses, monthly_report,
    pay_salary, set_opening, update_employee, who_is_in,
)
from backend.services.billing_service import add_invoice_item, create_invoice
from backend.services.doctor_finance_service import assign_line, set_rates
from backend.services.drawer_service import pay_doctor
from backend.services.payment_service import add_payment, refund_payment

TODAY = date.today()
MONTH = TODAY.strftime("%Y-%m")


@pytest.fixture()
def w(db, login_as):
    login_as("Administrator")
    patient = Patient(patient_code="P1", first_name="Sara", last_name="A", phone="1")
    doctor = Doctor(doctor_code="D1", first_name="Amr", last_name="F", specialty="e",
                    phone="1", email="a", active=True)
    db.add_all([patient, doctor])
    db.add(ServicePrice(name="Consultation", category="Exam", price=300))
    db.commit()
    set_rates(db, doctor.id, 30, 50)
    return db, patient, doctor


def test_opening_and_journal(w):
    db, patient, doctor = w
    set_opening(db, TODAY - timedelta(days=2), 1000, 500)
    assert get_opening(db)[1:] == (Decimal("1000.00"), Decimal("500.00"))

    inv = create_invoice(db, patient.id, None)
    add_invoice_item(db, inv.id, "Consultation", 1, 300)
    add_payment(db, inv.id, 200, "Cash")
    add_payment(db, inv.id, 100, "Card", "1")
    add_expense(db, TODAY, "Rent", 150, "Cash", "Dec")
    add_expense(db, TODAY, "Internet", 50, "Bank")

    j = day_journal(db, TODAY)
    assert j["open_cash"] == 1000 and j["open_bank"] == 500
    assert (j["in_cash"], j["in_bank"]) == (200, 100)
    assert (j["out_cash"], j["out_bank"]) == (150, 50)
    assert j["close_cash"] == 1050 and j["close_bank"] == 550
    assert j["invoiced"] == 300
    assert len(j["rows"]) == 4
    assert current_balances(db) == (Decimal("1050.00"), Decimal("550.00"))


def test_balance_rolls_over_days(w):
    db, patient, doctor = w
    set_opening(db, TODAY - timedelta(days=1), 100, 0)
    add_expense(db, TODAY - timedelta(days=1), "Water", 40, "Cash")
    assert day_journal(db, TODAY)["open_cash"] == 60
    assert day_journal(db, TODAY - timedelta(days=1))["open_cash"] == 100
    assert day_journal(db, TODAY - timedelta(days=5))["open_cash"] == 0


def test_no_opening_counts_from_the_beginning(w):
    db, *_ = w
    add_expense(db, TODAY - timedelta(days=3), "Water", 40, "Cash")
    assert day_journal(db, TODAY)["open_cash"] == -40


def test_refund_and_doctor_payout_are_money_out(w):
    db, patient, doctor = w
    inv = create_invoice(db, patient.id, None)
    add_invoice_item(db, inv.id, "Consultation", 1, 300)
    add_payment(db, inv.id, 300, "Cash")
    refund_payment(db, inv.id, 50, "Cash", "x")
    pay_doctor(db, doctor.id, 100)
    j = day_journal(db, TODAY)
    assert (j["in_cash"], j["out_cash"]) == (300, 150)
    cats = {k[0] for k in j["by_category"]}
    assert {"Refund", "Doctor payout", "Patient payment"} <= cats


def test_expense_rules(w, login_as):
    db, *_ = w
    for args in ((TODAY, "", 10), (TODAY, "Rent", 0), (TODAY, "Rent", -5),
                 (TODAY, "Rent", "abc"), (None, "Rent", 5)):
        with pytest.raises(Exception):
            add_expense(db, *args)
    with pytest.raises(Exception, match="Cash or Bank"):
        add_expense(db, TODAY, "Rent", 5, "Gold")
    e = add_expense(db, TODAY, "Rent", 5)
    assert [x.id for x in list_expenses(db, MONTH)] == [e.id]
    assert "Rent" in expense_categories(db)
    login_as("Receptionist")
    with pytest.raises(Exception):
        add_expense(db, TODAY, "Rent", 5)
    with pytest.raises(Exception):
        list_expenses(db, MONTH)
    login_as("Administrator")
    delete_expense(db, e.id)
    assert list_expenses(db, MONTH) == []
    with pytest.raises(Exception):
        delete_expense(db, e.id)
    with pytest.raises(Exception, match="month"):
        list_expenses(db, "2026-13")


def test_salaries(w):
    db, *_ = w
    emp = add_employee(db, "Mona", "Nurse", 3000)
    with pytest.raises(Exception):
        add_employee(db, " ", "x", 1)
    with pytest.raises(Exception):
        add_employee(db, "X", "x", -1)
    p = pay_salary(db, emp.id, MONTH, bonus=200, deductions=50)
    assert p.amount == 3150
    with pytest.raises(Exception, match="already"):
        pay_salary(db, emp.id, MONTH)
    rows = list_employees(db, MONTH)
    assert rows[0]["paid_amount"] == 3150
    assert list_employees(db, "2025-01")[0]["paid_amount"] is None
    assert day_journal(db, TODAY)["out_cash"] == 3150
    with pytest.raises(Exception, match="more than 0"):
        e2 = add_employee(db, "Z", "x", 100)
        pay_salary(db, e2.id, MONTH, deductions=100)
    update_employee(db, emp.id, "Mona", "Nurse", 3500, False)
    with pytest.raises(Exception, match="not active"):
        pay_salary(db, emp.id, "2099-01")


def test_attendance(w, login_as):
    db, *_ = w
    emp = add_employee(db, "Mona", "Nurse", 3000)
    check_in(db, emp.id)
    assert who_is_in(db) == ["Mona"]
    with pytest.raises(Exception, match="already"):
        check_in(db, emp.id)
    check_out(db, emp.id)
    with pytest.raises(Exception, match="not checked in"):
        check_out(db, emp.id)
    rows = list_attendance(db, TODAY, TODAY)
    assert len(rows) == 1 and rows[0]["hours"] is not None
    assert who_is_in(db) == []
    login_as("Doctor")
    with pytest.raises(Exception):
        check_in(db, emp.id)


def test_monthly_report(w):
    db, patient, doctor = w
    item = InventoryItem(item_code="LENS-1", item_name="Lens")
    db.add(item); db.commit()
    db.add(InventoryBatch(inventory_item_id=item.id, quantity_received=10,
                          quantity_remaining=10, unit_cost=40))
    db.commit()
    inv = create_invoice(db, patient.id, None)
    c = add_invoice_item(db, inv.id, "Consultation", 1, 300)
    add_invoice_item(db, inv.id, "Mystery fee", 1, 100)
    from backend.services.billing_service import _add_item_no_commit
    _add_item_no_commit(db, inv.id, "Lens", 2, 100, inventory_item_id=item.id)
    db.commit()
    assign_line(db, c.id, doctor.id, "B", "exam")
    add_payment(db, inv.id, 300, "Cash")
    add_expense(db, TODAY, "Rent", 100)
    emp = add_employee(db, "Mona", "Nurse", 500)
    pay_salary(db, emp.id, MONTH)

    r = monthly_report(db, MONTH)
    assert r["services"] == {"Exam": 300}
    assert r["materials"] == 200 and r["other"] == 100
    assert r["revenue"] == 600
    assert r["material_cost"] == 80
    assert r["expense_total"] == 100 and r["salaries"] == 500
    # collected 300 of 600 gross -> exam 50% of 300 x 0.5
    assert r["doctor_total"] == Decimal("75.00")
    assert r["costs"] == 80 + 100 + 500 + 75
    assert r["net"] == 600 - 755
    assert r["receivable"] == 300 and r["receivable_count"] == 1
    assert r["collected"] == 300


def test_opening_rules(w, login_as):
    db, *_ = w
    with pytest.raises(Exception):
        set_opening(db, "x", 1, 1)
    with pytest.raises(Exception):
        set_opening(db, TODAY, "abc", 1)
    login_as("Receptionist")
    with pytest.raises(Exception):
        set_opening(db, TODAY, 1, 1)