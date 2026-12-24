import pytest

from backend.services.doctor_service import create_doctor
from backend.services.inventory_service import create_category, stock_in
from backend.services.patient_service import create_patient
from backend.models.audit_log import AuditLog


def _new_patient(db, national_id="12345678901234"):
    return create_patient(
        db,
        first_name="Sara",
        last_name="Ali",
        phone="0100000000",
        national_id=national_id,
        gender="Female",
        date_of_birth=None,
        address="",
        notes=""
    )


def test_not_logged_in_is_refused(db):
    with pytest.raises(PermissionError):
        _new_patient(db)


def test_receptionist_can_register_patient(db, login_as):
    login_as("Receptionist")

    patient = _new_patient(db)

    assert patient.id is not None
    assert patient.patient_code.startswith("P")


def test_national_id_is_required_and_unique(db, login_as):
    login_as("Receptionist")

    with pytest.raises(ValueError, match="National ID is required"):
        _new_patient(db, national_id="")

    _new_patient(db)

    with pytest.raises(ValueError):
        _new_patient(db)


def test_receptionist_cannot_manage_doctors_or_inventory(db, login_as):
    login_as("Receptionist")

    with pytest.raises(PermissionError):
        create_doctor(db, "D1", "A", "B", "", "", "")

    with pytest.raises(PermissionError):
        create_category(db, "Drugs")

    with pytest.raises(PermissionError):
        stock_in(db, 1, 5)


def test_accountant_cannot_register_patient(db, login_as):
    login_as("Accountant")

    with pytest.raises(PermissionError):
        _new_patient(db)


def test_patient_creation_is_audited(db, login_as):
    login_as("Receptionist", user_id=7, username="rita")

    _new_patient(db)

    entry = (
        db.query(AuditLog)
        .filter(AuditLog.action == "PATIENT_CREATED")
        .one()
    )

    assert entry.username == "rita"
    assert entry.user_id == 7