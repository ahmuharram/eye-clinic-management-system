from decimal import Decimal

import pytest

from backend.models.billing import Billing
from backend.models.inventory import InventoryItem
from backend.models.inventory_transaction import InventoryTransaction
from backend.models.patient import Patient
from backend.services.billing_service import (
    create_invoice,
    add_invoice_item,
    add_inventory_item_to_invoice,
    update_payment_status
)


@pytest.fixture()
def setup(db, login_as):
    login_as("Administrator")

    patient = Patient(
        patient_code="P000001",
        first_name="A",
        last_name="B",
        phone="1"
    )
    item = InventoryItem(
        item_code="MED-1",
        item_name="Bandage",
        quantity=10,
        reorder_level=2,
        selling_price=Decimal("5.50")
    )

    db.add_all([patient, item])
    db.commit()

    # The invoice number is generated automatically (INV-000001)
    invoice = create_invoice(db, patient.id, None)

    return db, invoice, item


def test_invoice_number_is_generated(setup):
    _, invoice, _ = setup

    assert invoice.invoice_number == "INV-000001"


def test_invoice_total_adds_up(setup):
    db, invoice, _ = setup

    add_invoice_item(db, invoice.id, "Consultation", 1, 100)
    add_invoice_item(db, invoice.id, "Dressing", 2, "12.25")

    db.refresh(invoice)

    assert invoice.total_amount == Decimal("124.50")


def test_stock_item_reduces_stock_and_records_movement(setup):
    db, invoice, item = setup

    add_inventory_item_to_invoice(db, invoice.id, item.id, 3)

    db.refresh(item)
    db.refresh(invoice)

    assert item.quantity == 7
    assert invoice.total_amount == Decimal("16.50")

    movement = db.query(InventoryTransaction).one()

    assert movement.transaction_type == "OUT"
    assert movement.quantity == 3
    assert invoice.invoice_number in movement.reference


def test_not_enough_stock_changes_nothing(setup):
    db, invoice, item = setup

    with pytest.raises(Exception, match="Insufficient stock"):
        add_inventory_item_to_invoice(db, invoice.id, item.id, 99)

    db.refresh(item)
    db.refresh(invoice)

    assert item.quantity == 10
    assert (invoice.total_amount or 0) == 0
    assert db.query(InventoryTransaction).count() == 0


def test_paid_invoice_cannot_be_changed(setup):
    db, invoice, item = setup

    add_invoice_item(db, invoice.id, "Consultation", 1, 100)
    update_payment_status(db, invoice.id, "Paid")

    with pytest.raises(Exception, match="paid invoice"):
        add_invoice_item(db, invoice.id, "Extra", 1, 10)

    with pytest.raises(Exception, match="paid invoice"):
        add_inventory_item_to_invoice(db, invoice.id, item.id, 1)

    db.refresh(item)

    assert item.quantity == 10


def test_receptionist_can_bill_without_inventory_permission(setup, login_as):
    db, invoice, item = setup

    login_as("Receptionist")

    add_inventory_item_to_invoice(db, invoice.id, item.id, 1)

    db.refresh(item)

    assert item.quantity == 9