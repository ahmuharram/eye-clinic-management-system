from datetime import datetime, time

import pytest

from backend.models.doctor import Doctor
from backend.models.doctor_schedule import DoctorSchedule
from backend.models.patient import Patient
from backend.services.appointment_service import create_appointment


@pytest.fixture()
def people(db, login_as):
    login_as("Receptionist")

    doctor = Doctor(doctor_code="D1", first_name="D", last_name="R",
                    slot_minutes=15)
    other_doctor = Doctor(doctor_code="D2", first_name="E", last_name="S",
                          slot_minutes=15)
    patient = Patient(
        patient_code="P1", first_name="P", last_name="Q", phone="1",
        national_id="1111111"
    )
    other_patient = Patient(
        patient_code="P2", first_name="R", last_name="S", phone="2",
        national_id="2222222"
    )

    db.add_all([doctor, other_doctor, patient, other_patient])
    db.commit()

    # Appointments need a working schedule (Tuesday 2030-01-01)
    for d in (doctor, other_doctor):
        db.add(DoctorSchedule(
            doctor_id=d.id,
            weekday=NINE.weekday(),
            is_working=True,
            start_time=time(8, 0),
            end_time=time(17, 0),
            break_start=None,
            break_end=None
        ))
    db.commit()

    return db, doctor, other_doctor, patient, other_patient


NINE = datetime(2030, 1, 1, 9, 0)


def test_doctor_cannot_be_double_booked(people):
    db, doctor, _, patient, other_patient = people

    create_appointment(db, patient.id, doctor.id, NINE, 30, "")

    # 09:15 is a real slot but it is inside the 09:00-09:30 booking
    with pytest.raises(Exception, match="not available|doctor"):
        create_appointment(
            db, other_patient.id, doctor.id,
            datetime(2030, 1, 1, 9, 15), 30, ""
        )


def test_patient_cannot_be_double_booked(people):
    db, doctor, other_doctor, patient, _ = people

    create_appointment(db, patient.id, doctor.id, NINE, 30, "")

    # the other doctor is free at 09:15, but the patient is not
    with pytest.raises(Exception, match="patient"):
        create_appointment(
            db, patient.id, other_doctor.id,
            datetime(2030, 1, 1, 9, 15), 30, ""
        )


def test_back_to_back_appointments_are_allowed(people):
    db, doctor, _, patient, other_patient = people

    create_appointment(db, patient.id, doctor.id, NINE, 30, "")

    second = create_appointment(
        db, other_patient.id, doctor.id,
        datetime(2030, 1, 1, 9, 30), 30, ""
    )

    assert second.id is not None


def test_duration_must_be_positive(people):
    db, doctor, _, patient, _ = people

    with pytest.raises(Exception, match="Duration"):
        create_appointment(db, patient.id, doctor.id, NINE, 0, "")


def test_time_outside_the_schedule_is_refused(people):
    db, doctor, _, patient, _ = people

    with pytest.raises(Exception, match="does not work"):
        create_appointment(
            db, patient.id, doctor.id, datetime(2030, 1, 1, 20, 0), 30, ""
        )