from datetime import datetime, timedelta

import pytest

from backend.models.appointment import Appointment
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.services.waiting_service import (
    check_in,
    check_in_appointment,
    finish,
    call_in,
    get_expected_today,
    get_queue,
)


@pytest.fixture()
def day(db, login_as):
    login_as("Administrator")

    patients = [Patient(patient_code=f"P{i}", first_name=f"Pat{i}",
                        last_name="X", phone=str(i)) for i in range(3)]
    doctor = Doctor(doctor_code="D1", first_name="Doc", last_name="Y",
                    specialty="Eye", phone="1", email="d@x.com", active=True)
    db.add_all(patients + [doctor])
    db.commit()

    now = datetime.now().replace(microsecond=0)
    start = now.replace(hour=0, minute=0, second=0)

    def book(patient, hours, status="Scheduled", days=0):
        a = Appointment(patient_id=patient.id, doctor_id=doctor.id,
                        appointment_date=start + timedelta(hours=hours, days=days),
                        duration_minutes=20, status=status)
        db.add(a)
        db.commit()
        return a

    return db, patients, doctor, book


def test_only_todays_scheduled_appointments_in_time_order(day):
    db, p, d, book = day
    late = book(p[0], 15)
    early = book(p[1], 9)
    book(p[2], 11, status="Cancelled")
    book(p[2], 11, days=1)           # tomorrow
    book(p[2], 11, days=-1)          # yesterday

    rows = get_expected_today(db)

    assert [r["appointment_id"] for r in rows] == [early.id, late.id]
    assert rows[0]["patient"] == "Pat1 X" and rows[0]["doctor"] == "Dr. Doc Y"
    assert rows[0]["patient_code"] == "P1"


def test_one_click_check_in_removes_it_from_expected(day):
    db, p, d, book = day
    a = book(p[0], 9)
    book(p[1], 10)

    entry = check_in_appointment(db, a.id)

    assert entry.patient_id == p[0].id
    assert entry.appointment_id == a.id and entry.doctor_id == d.id
    assert [r["patient_id"] for r in get_expected_today(db)] == [p[1].id]
    assert [r["patient"] for r in get_queue(db)] == ["Pat0 X"]


def test_cannot_check_in_twice(day):
    db, p, d, book = day
    a = book(p[0], 9)
    check_in_appointment(db, a.id)

    with pytest.raises(Exception, match="already in the waiting room"):
        check_in_appointment(db, a.id)


def test_walk_in_of_an_expected_patient_hides_the_appointment(day):
    db, p, d, book = day
    book(p[0], 9)

    check_in(db, p[0].id)            # checked in by the old dialog

    assert get_expected_today(db) == []


def test_finished_visit_does_not_come_back(day):
    db, p, d, book = day
    a = book(p[0], 9)
    entry = check_in_appointment(db, a.id)
    call_in(db, entry.id)
    finish(db, entry.id)

    assert get_expected_today(db) == []


def test_cancelled_or_missing_appointment_is_refused(day):
    db, p, d, book = day
    a = book(p[0], 9, status="Cancelled")

    with pytest.raises(Exception, match="already cancelled"):
        check_in_appointment(db, a.id)

    with pytest.raises(Exception, match="no longer exists"):
        check_in_appointment(db, 9999)


def test_doctor_role_cannot_check_in(day, login_as):
    db, p, d, book = day
    a = book(p[0], 9)
    login_as("Doctor")

    with pytest.raises(Exception):
        check_in_appointment(db, a.id)
