from datetime import date, timedelta
from decimal import Decimal

import pytest

from backend.models.inventory import InventoryItem
from backend.models.inventory_batch import InventoryBatch
from backend.models.supplier import Supplier
from backend.services.batch_service import (
    get_expiring_batches,
    get_item_batches,
)
from backend.services.inventory_service import (
    apply_stock_in,
    apply_stock_out,
    create_item,
    stock_in,
    stock_out,
    update_item,
    write_off_batch,
)


def days(n):
    return date.today() + timedelta(days=n)


@pytest.fixture()
def lens(db, login_as):
    login_as("Administrator")

    return create_item(
        db, None, "Lens +20", None, 0, 5, "10", "40", None, None
    )


def remaining(db, item):
    return {
        b.batch_number: b.quantity_remaining
        for b in get_item_batches(db, item.id, include_empty=True)
    }


def test_each_delivery_is_its_own_batch(db, lens):
    stock_in(db, lens.id, 100, {"batch_number": "A1", "expiry_date": days(300),
                                "brand": "Acme", "unit_cost": "12"})
    stock_in(db, lens.id, 50, {"batch_number": "B2", "expiry_date": days(500),
                               "brand": "Zeta"})
    db.refresh(lens)

    assert lens.quantity == 150
    assert remaining(db, lens) == {"A1": 100, "B2": 50}
    assert lens.purchase_price == Decimal("12.00")


def test_item_expiry_shows_the_nearest_batch(db, lens):
    stock_in(db, lens.id, 10, {"expiry_date": days(500)})
    stock_in(db, lens.id, 10, {"expiry_date": days(100)})
    db.refresh(lens)

    assert lens.expiry_date == days(100)


def test_stock_out_uses_the_soonest_expiry_first(db, lens):
    stock_in(db, lens.id, 10, {"batch_number": "LATE", "expiry_date": days(500)})
    stock_in(db, lens.id, 10, {"batch_number": "SOON", "expiry_date": days(30)})
    stock_in(db, lens.id, 10, {"batch_number": "NONE"})

    stock_out(db, lens.id, 14)
    db.refresh(lens)

    assert remaining(db, lens) == {"SOON": 0, "LATE": 6, "NONE": 10}
    assert lens.quantity == 16
    # the emptied batch no longer decides the expiry
    assert lens.expiry_date == days(500)


def test_expired_stock_is_not_sold(db, lens):
    old = InventoryBatch(
        inventory_item_id=lens.id, batch_number="OLD",
        expiry_date=days(-5), quantity_received=10, quantity_remaining=10)
    db.add(old)
    lens.quantity = 10
    db.commit()

    with pytest.raises(Exception, match="expired"):
        stock_out(db, lens.id, 1)

    stock_in(db, lens.id, 5, {"batch_number": "NEW", "expiry_date": days(90)})
    stock_out(db, lens.id, 5)

    with pytest.raises(Exception, match="Insufficient"):
        stock_out(db, lens.id, 1)


def test_write_off_empties_batch_and_clears_expiry(db, lens):
    stock_in(db, lens.id, 4, {"batch_number": "X", "expiry_date": days(1)})
    batch = get_item_batches(db, lens.id)[0]

    write_off_batch(db, batch.id, 4, "Damaged")
    db.refresh(lens)

    assert lens.quantity == 0
    assert lens.expiry_date is None


def test_write_off_needs_reason_and_valid_quantity(db, lens):
    stock_in(db, lens.id, 4, {"batch_number": "X"})
    batch = get_item_batches(db, lens.id)[0]

    with pytest.raises(Exception, match="reason"):
        write_off_batch(db, batch.id, 1, " ")

    with pytest.raises(Exception, match="Only"):
        write_off_batch(db, batch.id, 9, "lost")

    with pytest.raises(Exception):
        write_off_batch(db, batch.id, 0, "lost")


def test_write_off_needs_permission(db, lens, login_as):
    stock_in(db, lens.id, 4, {"batch_number": "X"})
    batch = get_item_batches(db, lens.id)[0]

    login_as("Receptionist")

    with pytest.raises(Exception):
        write_off_batch(db, batch.id, 1, "lost")


def test_stock_without_batches_still_works(db, lens):
    # items from before batches: quantity but no batch rows
    old = InventoryItem(
        item_code="OLD-1", item_name="Old", quantity=10, reorder_level=1)
    db.add(old)
    db.commit()

    apply_stock_out(db, old.id, 4)
    db.commit()
    db.refresh(old)

    assert old.quantity == 6


def test_returned_stock_goes_back_to_a_batch(db, lens):
    stock_in(db, lens.id, 10, {"batch_number": "A"})
    apply_stock_out(db, lens.id, 10)
    db.commit()

    apply_stock_in(db, lens.id, 3, "Invoice line removed")
    db.commit()
    db.refresh(lens)

    assert lens.quantity == 3
    assert remaining(db, lens) == {"A": 3}


def test_new_item_with_opening_stock_gets_a_batch(db, login_as):
    login_as("Administrator")

    item = create_item(
        db, None, "Drops", None, 20, 5, "3", "9", days(200), None)

    batches = get_item_batches(db, item.id)

    assert len(batches) == 1
    assert batches[0].quantity_remaining == 20
    assert batches[0].expiry_date == days(200)


def test_editing_an_item_keeps_batch_expiry(db, lens):
    stock_in(db, lens.id, 10, {"expiry_date": days(100)})
    db.refresh(lens)

    update_item(
        db, lens, "Lens +20", None, 5, "10", "40", days(999), None
    )
    db.refresh(lens)

    assert lens.expiry_date == days(100)


def test_supplier_is_taken_from_the_suppliers_list(db, lens):
    supplier = Supplier(supplier_code="S1", supplier_name="MedCo")
    db.add(supplier)
    db.commit()

    stock_in(db, lens.id, 5, {"supplier_id": supplier.id})

    assert get_item_batches(db, lens.id)[0].supplier == "MedCo"


def test_bad_cost_is_refused(db, lens):
    with pytest.raises(Exception, match="cost"):
        stock_in(db, lens.id, 5, {"unit_cost": "abc"})

    with pytest.raises(Exception, match="cost"):
        stock_in(db, lens.id, 5, {"unit_cost": "-3"})


def test_expiring_list_is_per_batch(db, lens):
    stock_in(db, lens.id, 5, {"batch_number": "SOON", "expiry_date": days(20)})
    stock_in(db, lens.id, 5, {"batch_number": "FAR", "expiry_date": days(400)})

    rows = get_expiring_batches(db, 60)

    assert [r["batch"] for r in rows] == ["SOON"]
    assert rows[0]["quantity"] == 5
