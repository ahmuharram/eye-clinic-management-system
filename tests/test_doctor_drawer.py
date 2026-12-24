from datetime import date
from decimal import Decimal

import pytest

from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.models.service_price import ServicePrice
from backend.security.session import get_current_user
from backend.services.billing_service import (
    add_invoice_item,
    create_invoice,
)
from backend.services.doctor_finance_service import (
    add_adjustment,
    all_doctor_balances,
    assign_line,
    auto_link_consumable,
    delete_package,
    doctor_balance,
    doctor_lines,
    doctor_statement,
    get_rates,
    list_packages,
    set_package,
    set_rates,
)
from backend.services.drawer_service import (
    get_drawer,
    get_handover_print_data,
    hand_over,
    list_handovers,
    pay_doctor,
)
from backend.services.invoice_line_service import remove_invoice_item
from backend.services.payment_service import (
    add_discount,
    add_payment,
    refund_payment,
)
from backend.services.user_service import create_user

PASSWORD = "Strong#Pass123"


@pytest.fixture()
def world(db, login_as):
    login_as("Administrator")

    patient = Patient(
        patient_code="P1", first_name="Sara", last_name="Ali", phone="1")
    db.add(patient)

    doctor = Doctor(
        doctor_code="D1", first_name="Amr", last_name="Morgan",
        specialty="Eye", phone="1", email="a@x.com", active=True)
    other = Doctor(
        doctor_code="D2", first_name="Mona", last_name="Said",
        specialty="Eye", phone="2", email="b@x.com", active=True)
    db.add_all([doctor, other])

    exam = ServicePrice(name="Consultation", category="Exam", price=300)
    surgery = ServicePrice(name="Cataract surgery", category="Surgery",
                           price=5000)
    db.add_all([exam, surgery])
    db.commit()

    set_rates(db, doctor.id, 30, 50)

    invoice = create_invoice(db, patient.id, None)

    return db, patient, doctor, other, exam, surgery, invoice


def line(db, invoice, description, price):
    return add_invoice_item(db, invoice.id, description, 1, price)


def earned(db, doctor):
    return sum(r["earned"] for r in doctor_lines(db, doctor.id))


def test_rates_are_validated(world):
    db, _p, doctor, *_ = world

    assert get_rates(db, doctor.id) == (Decimal("30"), Decimal("50"))

    for bad in (-1, 101, "abc"):
        with pytest.raises(Exception):
            set_rates(db, doctor.id, bad, 10)


def test_only_admin_sets_rates(world, login_as):
    db, _p, doctor, *_ = world

    login_as("Receptionist")

    with pytest.raises(Exception):
        set_rates(db, doctor.id, 10, 10)


def test_exam_share_follows_what_was_collected(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    item = line(db, invoice, "Consultation", 300)
    assign_line(db, item.id, doctor.id, "B", "exam")

    assert earned(db, doctor) == 0          # nothing collected yet

    add_payment(db, invoice.id, 150, "Cash")
    assert earned(db, doctor) == Decimal("75.00")   # 50% x half collected

    add_payment(db, invoice.id, 150, "Cash")
    assert earned(db, doctor) == Decimal("150.00")


def test_consumables_are_taken_off_an_operation(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    surgery = line(db, invoice, "Cataract surgery", 5000)
    lens = line(db, invoice, "Lens", 1000)

    assign_line(db, surgery.id, doctor.id, "R", "operation")
    assign_line(db, lens.id, None, for_item_id=surgery.id)

    add_payment(db, invoice.id, 6000, "Cash")

    assert earned(db, doctor) == Decimal("1200.00")   # 30% of 5000-1000


def test_package_keeps_a_fixed_amount_for_the_centre(world):
    db, _p, doctor, _o, _e, surgery_service, invoice = world

    set_package(db, doctor.id, surgery_service.id, 2000)

    surgery = line(db, invoice, "Cataract surgery", 5000)
    lens = line(db, invoice, "Lens", 1000)

    assign_line(db, surgery.id, doctor.id, "R", "operation")
    assign_line(db, lens.id, None, for_item_id=surgery.id)

    add_payment(db, invoice.id, 6000, "Cash")

    assert earned(db, doctor) == Decimal("2000.00")   # 5000-2000-1000


def test_general_package_applies_to_any_doctor(world):
    db, _p, doctor, other, _e, surgery_service, invoice = world

    set_package(db, None, surgery_service.id, 1500)
    set_package(db, other.id, surgery_service.id, 500)

    assert {p["doctor"] for p in list_packages(db)} == {
        "Any doctor", "Dr. Mona Said"}

    surgery = line(db, invoice, "Cataract surgery", 5000)
    assign_line(db, surgery.id, doctor.id, "R", "operation")
    add_payment(db, invoice.id, 5000, "Cash")

    assert earned(db, doctor) == Decimal("3500.00")   # general: 5000-1500

    package_id = [p["id"] for p in list_packages(db)][0]
    delete_package(db, package_id)


def test_changing_rates_later_does_not_rewrite_old_invoices(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    item = line(db, invoice, "Consultation", 300)
    assign_line(db, item.id, doctor.id, "B", "exam")
    add_payment(db, invoice.id, 300, "Cash")

    set_rates(db, doctor.id, 90, 90)

    assert earned(db, doctor) == Decimal("150.00")


def test_discount_lowers_the_share(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    surgery = line(db, invoice, "Cataract surgery", 5000)
    assign_line(db, surgery.id, doctor.id, "R", "operation")

    add_discount(db, invoice.id, "Staff", amount=500)
    add_payment(db, invoice.id, 4500, "Cash")

    # 30% of 5000 = 1500, but only 90% of the lines were collected
    assert earned(db, doctor) == Decimal("1350.00")


def test_refund_lowers_the_share(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    item = line(db, invoice, "Consultation", 300)
    assign_line(db, item.id, doctor.id, "B", "exam")
    add_payment(db, invoice.id, 300, "Cash")
    refund_payment(db, invoice.id, 150, "Cash", "Cancelled")

    assert earned(db, doctor) == Decimal("75.00")


def test_unassigned_and_other_doctors_lines_are_not_counted(world):
    db, _p, doctor, other, _e, _s, invoice = world

    mine = line(db, invoice, "Consultation", 300)
    theirs = line(db, invoice, "Consultation", 300)
    line(db, invoice, "Dressing", 50)

    assign_line(db, mine.id, doctor.id, "B", "exam")
    assign_line(db, theirs.id, other.id, "B", "exam")
    add_payment(db, invoice.id, 650, "Cash")

    assert len(doctor_lines(db, doctor.id)) == 1


def test_balance_adjustments_and_payouts(world, login_as):
    db, _p, doctor, _o, _e, _s, invoice = world

    item = line(db, invoice, "Consultation", 300)
    assign_line(db, item.id, doctor.id, "B", "exam")
    add_payment(db, invoice.id, 300, "Cash")

    add_adjustment(db, doctor.id, 100, "Bonus")
    add_adjustment(db, doctor.id, -30, "Late")

    assert doctor_balance(db, doctor.id) == (
        Decimal("220.00"), Decimal("0.00"), Decimal("220.00"))

    pay_doctor(db, doctor.id, 100)

    earned_total, paid, owed = doctor_balance(db, doctor.id)
    assert (paid, owed) == (Decimal("100.00"), Decimal("120.00"))

    statement = doctor_statement(db, doctor.id, date.today(), date.today())
    assert statement["balance"] == Decimal("120.00")
    assert len(statement["lines"]) == 1
    assert len(statement["adjustments"]) == 2
    assert statement["period_paid"] == Decimal("100.00")

    assert all_doctor_balances(db)[0]["owed"] == Decimal("120.00")


def test_adjustment_rules(world, login_as):
    db, _p, doctor, *_ = world

    with pytest.raises(Exception, match="what this amount"):
        add_adjustment(db, doctor.id, 10, " ")

    with pytest.raises(Exception):
        add_adjustment(db, doctor.id, 0, "x")

    login_as("Doctor")

    with pytest.raises(Exception):
        add_adjustment(db, doctor.id, 10, "x")


def test_removing_a_line_removes_its_doctor_details(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    item = line(db, invoice, "Consultation", 300)
    assign_line(db, item.id, doctor.id, "B", "exam")

    remove_invoice_item(db, invoice.id, item.id)

    assert doctor_lines(db, doctor.id) == []


def test_a_paid_invoice_cannot_be_reassigned_except_by_admin(world, login_as):
    db, _p, doctor, other, _e, _s, invoice = world

    item = line(db, invoice, "Consultation", 300)
    assign_line(db, item.id, doctor.id, "B", "exam")
    add_payment(db, invoice.id, 300, "Cash")

    login_as("Receptionist")

    with pytest.raises(Exception, match="paid"):
        assign_line(db, item.id, other.id, "B", "exam")

    login_as("Administrator")
    assign_line(db, item.id, other.id, "B", "exam")


def test_consumable_links_itself_when_there_is_one_procedure(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    surgery = line(db, invoice, "Cataract surgery", 5000)
    assign_line(db, surgery.id, doctor.id, "R", "operation")

    lens = line(db, invoice, "Lens", 1000)

    assert auto_link_consumable(db, lens.id) is True

    add_payment(db, invoice.id, 6000, "Cash")

    assert earned(db, doctor) == Decimal("1200.00")


# ---------------------------------------------------------------- drawer

def test_cash_is_in_the_drawer_but_card_is_not(world):
    db, _p, _d, _o, _e, _s, invoice = world

    line(db, invoice, "Dressing", 500)

    add_payment(db, invoice.id, 200, "Cash")
    add_payment(db, invoice.id, 100, "Card", "1234")

    drawer = get_drawer(db)

    assert drawer["collected"] == Decimal("200.00")
    assert len(drawer["payments"]) == 1


def test_cash_refund_reduces_the_drawer(world):
    db, _p, _d, _o, _e, _s, invoice = world

    line(db, invoice, "Dressing", 500)
    add_payment(db, invoice.id, 500, "Cash")
    refund_payment(db, invoice.id, 100, "Cash", "Mistake")

    assert get_drawer(db)["net"] == Decimal("400.00")


def test_paying_a_doctor_out_of_the_drawer(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    line(db, invoice, "Dressing", 500)
    add_payment(db, invoice.id, 500, "Cash")

    pay_doctor(db, doctor.id, 200)

    drawer = get_drawer(db)
    assert (drawer["collected"], drawer["paid"], drawer["net"]) == (
        Decimal("500.00"), Decimal("200.00"), Decimal("300.00"))

    with pytest.raises(Exception, match="only"):
        pay_doctor(db, doctor.id, 301)

    for bad in (0, -5, "abc"):
        with pytest.raises(Exception):
            pay_doctor(db, doctor.id, bad)


def test_handover_closes_the_drawer(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    create_user(db, get_current_user(), "cashier", PASSWORD, "Receptionist")

    line(db, invoice, "Dressing", 500)
    add_payment(db, invoice.id, 500, "Cash")
    pay_doctor(db, doctor.id, 100)

    with pytest.raises(Exception, match="wrong"):
        hand_over(db, "cashier", "nope")

    with pytest.raises(Exception, match="wrong"):
        hand_over(db, "ghost", PASSWORD)

    handover = hand_over(db, "cashier", PASSWORD, "End of day")

    assert (handover.collected, handover.doctors_paid, handover.net) == (
        Decimal("500.00"), Decimal("100.00"), Decimal("400.00"))

    # the person at the computer is still the logged-in one
    assert get_current_user().username != "cashier"

    drawer = get_drawer(db)
    assert drawer["net"] == 0 and drawer["payments"] == []

    with pytest.raises(Exception, match="empty"):
        hand_over(db, "cashier", PASSWORD)

    data = get_handover_print_data(db, handover.id)
    assert data["net"] == 400 and len(data["payments"]) == 1
    assert len(data["payouts"]) == 1
    assert len(list_handovers(db)) == 1


def test_nothing_to_hand_over_when_doctors_took_everything(world):
    db, _p, doctor, _o, _e, _s, invoice = world

    create_user(db, get_current_user(), "cashier", PASSWORD, "Receptionist")

    line(db, invoice, "Dressing", 500)
    add_payment(db, invoice.id, 500, "Cash")
    pay_doctor(db, doctor.id, 500)

    with pytest.raises(Exception, match="zero"):
        hand_over(db, "cashier", PASSWORD)


def test_roles(world, login_as):
    db, _p, doctor, *_ = world

    login_as("Doctor")

    with pytest.raises(Exception):
        get_drawer(db)

    login_as("Inventory Manager")

    with pytest.raises(Exception):
        get_drawer(db)

    login_as("Accountant")
    get_drawer(db)
