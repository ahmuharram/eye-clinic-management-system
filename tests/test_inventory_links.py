import pytest

from backend.services.inventory_service import (
    create_item,
    get_item_by_code,
    update_item,
)
from backend.services.supplier_service import (
    create_supplier,
    get_supplier_choices,
    update_supplier,
)


def _item(db, code="LEN-1", supplier="", supplier_id=None):
    return create_item(
        db, item_code=code, item_name="Lens", category_id=None, quantity=5,
        reorder_level=1, purchase_price=1, selling_price=2,
        expiry_date=None, supplier=supplier, supplier_id=supplier_id)


def _update(db, item, **extra):
    values = dict(
        item_name=item.item_name, category_id=None, reorder_level=1,
        purchase_price=1, selling_price=2, expiry_date=None,
        supplier=item.supplier or "")
    values.update(extra)
    return update_item(db, item, **values)


def test_item_code_can_be_changed(db, login_as):
    login_as("Administrator")
    item = _item(db)

    _update(db, item, item_code="  len-9 ")

    assert item.item_code == "LEN-9"
    assert get_item_by_code(db, "LEN-1") is None
    assert get_item_by_code(db, "LEN-9").id == item.id


def test_item_code_must_stay_unique(db, login_as):
    login_as("Administrator")
    first = _item(db, "A-1")
    _item(db, "B-2")

    with pytest.raises(Exception, match="already exists"):
        _update(db, first, item_code="b-2")

    with pytest.raises(Exception, match="required"):
        _update(db, first, item_code="   ")

    assert first.item_code == "A-1"


def test_keeping_the_same_code_is_fine(db, login_as):
    login_as("Administrator")
    item = _item(db, "A-1")

    _update(db, item, item_code="A-1", item_name="Lens 2")

    assert item.item_code == "A-1" and item.item_name == "Lens 2"


def test_supplier_is_linked_and_follows_renames(db, login_as):
    login_as("Administrator")
    supplier = create_supplier(db, supplier_name="Optix Co",
                               phone="0100", email=None, address=None)

    item = _item(db, supplier_id=supplier.id)

    assert item.supplier_id == supplier.id
    assert item.supplier == "Optix Co"

    update_supplier(db, supplier.id, "Optix Egypt", phone="0100")
    db.refresh(item)

    assert item.supplier == "Optix Egypt"


def test_supplier_can_be_left_empty_or_removed(db, login_as):
    login_as("Administrator")
    supplier = create_supplier(db, supplier_name="Optix Co",
                               phone=None, email=None, address=None)

    item = _item(db, supplier_id=supplier.id)

    _update(db, item, supplier="", supplier_id=None)

    assert item.supplier_id is None and item.supplier is None


def test_unknown_supplier_id_is_refused(db, login_as):
    login_as("Administrator")

    with pytest.raises(Exception, match="no longer exists"):
        _item(db, supplier_id=99999)


def test_supplier_choices_for_the_item_forms(db, login_as):
    login_as("Administrator")
    create_supplier(db, supplier_name="Optix Co", phone="0100",
                    email="a@b.com", address=None)

    choices = get_supplier_choices(db)

    assert choices[0]["name"] == "Optix Co"
    assert choices[0]["code"].startswith("SUP")

    login_as("Doctor")

    with pytest.raises(PermissionError):
        get_supplier_choices(db)
