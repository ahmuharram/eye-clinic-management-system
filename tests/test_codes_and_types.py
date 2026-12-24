from datetime import datetime

import pytest

from backend.services.appointment_service import create_appointment
from backend.services.inventory_service import (
    create_item,
    generate_item_code,
)


def _item(db, code=None, name="Lens"):
    return create_item(
        db, item_code=code, item_name=name, category_id=None, quantity=1,
        reorder_level=0, purchase_price=1, selling_price=2,
        expiry_date=None, supplier="")


def test_item_codes_are_numbered_by_the_system(db, login_as):
    login_as("Administrator")

    first = _item(db, name="A")
    second = _item(db, name="B")
    third = _item(db, code="", name="C")

    assert first.item_code == "ITM-000001"
    assert second.item_code == "ITM-000002"
    assert third.item_code == "ITM-000003"


def test_old_codes_do_not_disturb_the_numbering(db, login_as):
    login_as("Administrator")

    _item(db, code="1", name="Old one")
    _item(db, code="MED-77", name="Old two")

    assert generate_item_code(db) == "ITM-000001"

    new = _item(db, name="New")
    assert new.item_code == "ITM-000001"
    assert generate_item_code(db) == "ITM-000002"


def test_appointment_type_must_be_known(db, login_as):
    login_as("Administrator")

    with pytest.raises(Exception, match="Consultation or Follow-up"):
        create_appointment(
            db, patient_id=1, doctor_id=1,
            appointment_date=datetime(2030, 1, 1, 10, 0),
            duration_minutes=15, notes="", appointment_type="Checkup")
