from datetime import datetime

import pytest

from backend.models.appointment import Appointment
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.services.patient_service import (
    create_patient,
    delete_patient,
    get_delete_blockers
)


def _patient(db, national_id="12345678901234"):
    return create_patient(
        db, first_name="Sara", last_name="Ali", phone="0100000000",
        national_id=national_id, gender="", date_of_birth=None,
        address="", notes=""
    )


def test_administrator_can_delete_a_patient_without_records(db, login_as):
    login_as("Administrator")

    patient = _patient(db)
    patient_id = patient.id

    delete_patient(db, patient_id)

    assert db.query(Patient).filter(Patient.id == patient_id).count() == 0


def test_patient_with_an_appointment_cannot_be_deleted(db, login_as):
    login_as("Administrator")

    patient = _patient(db)
    doctor = Doctor(doctor_code="D1", first_name="D", last_name="R")
    db.add(doctor)
    db.commit()

    db.add(Appointment(
        patient_id=patient.id, doctor_id=doctor.id,
        appointment_date=datetime(2030, 1, 1, 9, 0),
        duration_minutes=30, status="Scheduled"
    ))
    db.commit()

    assert get_delete_blockers(db, patient.id) == {"appointments": 1}

    with pytest.raises(ValueError, match="1 appointment"):
        delete_patient(db, patient.id)

    assert db.query(Patient).count() == 1


def test_receptionist_cannot_delete(db, login_as):
    login_as("Administrator")
    patient = _patient(db)

    login_as("Receptionist")

    with pytest.raises(PermissionError):
        delete_patient(db, patient.id)
