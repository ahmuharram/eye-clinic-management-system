from decimal import Decimal

import pytest

from backend.models.billing import Billing
from backend.models.patient import Patient
from backend.services.billing_service import (
    add_invoice_item,
    create_invoice,
)
from backend.services.invoice_line_service import remove_invoice_item
from backend.services.payment_service import (
    add_discount,
    add_payment,
    generate_receipt_number,
    get_cash_closing,
    get_invoice_payments,
    get_receipt_data,
    recalculate_invoice,
    refund_payment,
    status_for,
)


@pytest.fixture()
def setup(db, login_as):
    login_as("Administrator")

    patient = Patient(
        patient_code="P000001", first_name="A", last_name="B", phone="1"
    )
    db.add(patient)
    db.commit()

    invoice = create_invoice(db, patient.id, None)
    add_invoice_item(db, invoice.id, "Consultation", 1, 300)

    db.refresh(invoice)

    return db, invoice


def test_status_rules():
    assert status_for(300, 0) == "Unpaid"
    assert status_for(300, 100) == "Partial"
    assert status_for(300, 300) == "Paid"
    assert status_for(0, 0) == "Unpaid"


def test_part_payment_makes_invoice_partial(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 100, "Cash")
    db.refresh(invoice)

    assert invoice.payment_status == "Partial"
    assert invoice.paid_amount == Decimal("100.00")


def test_two_payments_complete_the_invoice(setup):
    db, invoice = setup

    first = add_payment(db, invoice.id, 100, "Cash")
    second = add_payment(db, invoice.id, 200, "Card", "1234")
    db.refresh(invoice)

    assert invoice.payment_status == "Paid"
    assert invoice.paid_amount == Decimal("300.00")
    assert first.receipt_number == "RCT-000001"
    assert second.receipt_number == "RCT-000002"


def test_cannot_pay_more_than_the_balance(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 250, "Cash")

    with pytest.raises(Exception, match="more than"):
        add_payment(db, invoice.id, 100, "Cash")


def test_bad_amounts_and_methods_are_refused(setup):
    db, invoice = setup

    for bad in (0, -5, "abc", ""):
        with pytest.raises(Exception):
            add_payment(db, invoice.id, bad, "Cash")

    with pytest.raises(Exception, match="how the money"):
        add_payment(db, invoice.id, 10, "Gold")


def test_paid_invoice_takes_no_more_payments(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 300, "Cash")

    with pytest.raises(Exception, match="fully paid"):
        add_payment(db, invoice.id, 1, "Cash")


def test_refund_reopens_the_invoice(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 300, "Cash")
    refund_payment(db, invoice.id, 100, "Cash", "Patient cancelled lens")
    db.refresh(invoice)

    assert invoice.paid_amount == Decimal("200.00")
    assert invoice.payment_status == "Partial"


def test_refund_needs_reason_and_cannot_exceed_paid(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 100, "Cash")

    with pytest.raises(Exception, match="reason"):
        refund_payment(db, invoice.id, 50, "Cash", " ")

    with pytest.raises(Exception, match="Only"):
        refund_payment(db, invoice.id, 500, "Cash", "oops")


def test_only_privileged_roles_refund(setup, login_as):
    db, invoice = setup

    add_payment(db, invoice.id, 100, "Cash")

    login_as("Receptionist")

    with pytest.raises(Exception):
        refund_payment(db, invoice.id, 10, "Cash", "x")

    # but a receptionist can take a payment
    add_payment(db, invoice.id, 50, "Cash")


def test_percent_discount_lowers_total(setup):
    db, invoice = setup

    add_discount(db, invoice.id, "Staff", percent=10)
    db.refresh(invoice)

    assert invoice.total_amount == Decimal("270.00")


def test_amount_discount_and_paying_the_rest(setup):
    db, invoice = setup

    add_discount(db, invoice.id, "Old patient", amount=50)
    add_payment(db, invoice.id, 250, "Cash")
    db.refresh(invoice)

    assert invoice.payment_status == "Paid"


def test_discount_needs_reason_and_permission(setup, login_as):
    db, invoice = setup

    with pytest.raises(Exception, match="reason"):
        add_discount(db, invoice.id, "", amount=10)

    login_as("Receptionist")

    with pytest.raises(Exception):
        add_discount(db, invoice.id, "x", amount=10)


def test_discount_cannot_go_below_amount_paid(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 250, "Cash")

    with pytest.raises(Exception, match="already paid"):
        add_discount(db, invoice.id, "x", amount=100)


def test_removing_a_line_cannot_undercut_payments(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 200, "Cash")

    from backend.models.billing_item import BillingItem

    line = db.query(BillingItem).filter(
        BillingItem.billing_id == invoice.id).first()

    with pytest.raises(Exception, match="below"):
        remove_invoice_item(db, invoice.id, line.id)


def test_adding_a_line_to_a_paid_invoice_is_blocked(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 300, "Cash")

    with pytest.raises(Exception, match="paid"):
        add_invoice_item(db, invoice.id, "Extra", 1, 10)


def test_adding_a_line_to_partial_invoice_raises_balance(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 100, "Cash")
    add_invoice_item(db, invoice.id, "Extra", 1, 50)
    db.refresh(invoice)

    assert invoice.total_amount == Decimal("350.00")
    assert invoice.payment_status == "Partial"


def test_receipt_data_and_payment_list(setup):
    db, invoice = setup

    payment = add_payment(db, invoice.id, 100, "Instapay", "ref1", "note")

    data = get_receipt_data(db, payment.id)

    assert data["number"] == "RCT-000001"
    assert data["amount"] == 100
    assert data["balance"] == 200
    assert data["patient"]["name"] == "A B"
    assert len(get_invoice_payments(db, invoice.id)) == 1


def test_receipt_numbers_keep_counting(setup):
    db, invoice = setup

    add_payment(db, invoice.id, 10, "Cash")

    assert generate_receipt_number(db) == "RCT-000002"


def test_cash_closing_totals(setup):
    from datetime import date

    db, invoice = setup

    add_payment(db, invoice.id, 200, "Cash")
    add_payment(db, invoice.id, 100, "Card")
    refund_payment(db, invoice.id, 50, "Cash", "mistake")

    report = get_cash_closing(db, date.today())

    assert report["received"] == 300
    assert report["refunded"] == 50
    assert report["net"] == 250
    assert report["by_method"] == {"Card": 100.0, "Cash": 150.0}
    assert len(report["payments"]) == 3


def test_cash_closing_needs_permission(setup, login_as):
    from datetime import date

    db, _ = setup
    login_as("Doctor")

    with pytest.raises(Exception):
        get_cash_closing(db, date.today())
