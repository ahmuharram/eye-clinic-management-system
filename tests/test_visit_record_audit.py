from datetime import date, timedelta

import pytest

from backend.models.audit_log import AuditLog
from backend.services.audit_service import (
    get_audit_entries,
    get_audit_filter_values,
    log_action,
)
from backend.services.patient_service import create_patient
from backend.services.visit_service import (
    create_visit,
    get_known_medications,
    get_visit_items,
    get_visit_print_data,
)


def _patient(db, login_as):
    # the receptionist/administrator registers patients, not the doctor
    login_as("Administrator")
    return create_patient(
        db, first_name="Sara", last_name="Ali", phone="0100000000",
        national_id="29001011234567", gender="", date_of_birth=None,
        address="", notes=""
    )


# ---------------- visit record ----------------

def test_visit_saves_eye_exam_and_medicines(db, login_as):
    patient = _patient(db, login_as)
    login_as("Doctor")

    visit = create_visit(
        db, patient.id, complaint="Blurred vision", diagnosis="Cataract",
        history="Diabetic", va_od="6/18", va_os="6/9",
        iop_od="16", iop_os="15.5",
        follow_up_date=date.today() + timedelta(days=7),
        prescription=[
            {"medication": "Tobradex", "dose": "1 drop"},
            {"medication": "   "},          # empty rows are dropped
        ],
    )

    assert visit.va_od == "6/18"
    assert float(visit.iop_os) == 15.5
    assert [i.medication for i in get_visit_items(db, visit.id)] == \
        ["Tobradex"]
    assert "Tobradex" in get_known_medications(db)


def test_bad_eye_pressure_is_refused(db, login_as):
    patient = _patient(db, login_as)
    login_as("Doctor")

    with pytest.raises(ValueError):
        create_visit(db, patient.id, complaint="x", iop_od="abc")

    with pytest.raises(ValueError):
        create_visit(db, patient.id, complaint="x", iop_od="500")


def test_follow_up_cannot_be_in_the_past(db, login_as):
    patient = _patient(db, login_as)
    login_as("Doctor")

    with pytest.raises(ValueError):
        create_visit(db, patient.id, complaint="x",
                     follow_up_date=date.today() - timedelta(days=1))


def test_receptionist_cannot_record_or_print_visits(db, login_as):
    patient = _patient(db, login_as)
    login_as("Doctor")
    visit = create_visit(db, patient.id, complaint="x")

    login_as("Receptionist")

    with pytest.raises(PermissionError):
        create_visit(db, patient.id, complaint="y")

    with pytest.raises(PermissionError):
        get_visit_print_data(db, visit.id)


def test_print_data_has_the_patient_and_medicines(db, login_as):
    patient = _patient(db, login_as)
    login_as("Doctor")
    visit = create_visit(
        db, patient.id, complaint="x", diagnosis="Dry eye",
        prescription=[{"medication": "Tears", "frequency": "3 times"}]
    )

    data = get_visit_print_data(db, visit.id)

    assert data["patient"]["name"] == "Sara Ali"
    assert data["visit"]["diagnosis"] == "Dry eye"
    assert data["items"][0]["medication"] == "Tears"


# ---------------- audit screen ----------------

def test_only_the_administrator_can_read_the_audit_log(db, login_as):
    login_as("Receptionist")

    with pytest.raises(PermissionError):
        get_audit_entries(db)


def test_audit_filters_and_paging(db, login_as):
    login_as("Administrator")

    for i in range(5):
        log_action(db, "PATIENT_CREATED", "patient", i, f"n{i}",
                   username="rita", user_id=2)
    log_action(db, "LOGIN_FAILED", "user", 1, "bad password",
               username="omar", user_id=3)
    db.commit()

    entries, more = get_audit_entries(db, username="rita")
    assert len(entries) == 5 and not more
    assert entries[0].entity_id == 4          # newest first

    entries, more = get_audit_entries(db, limit=2)
    assert len(entries) == 2 and more

    entries, _ = get_audit_entries(db, action="LOGIN_FAILED")
    assert [e.username for e in entries] == ["omar"]

    entries, _ = get_audit_entries(db, text="n3")
    assert len(entries) == 1

    users, actions = get_audit_filter_values(db)
    assert {"rita", "omar"} <= set(users)
    assert {"PATIENT_CREATED", "LOGIN_FAILED"} <= set(actions)
