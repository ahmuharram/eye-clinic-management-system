from datetime import date, datetime, time, timedelta

import pytest

from backend.models.appointment import Appointment
from backend.models.batch16 import PatientArchive
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.services import archive_service as archive
from backend.services import reminder_service as reminders

TODAY = date.today()


@pytest.fixture()
def people(db, login_as):
    login_as("Administrator")

    sara = Patient(patient_code="P1", first_name="Sara", last_name="Ali",
                   phone="01011111111", national_id="29805140112345")
    omar = Patient(patient_code="P2", first_name="Omar", last_name="Nabil",
                   phone="0222333444", national_id="30001010112342")
    db.add_all([sara, omar])
    db.commit()

    return db, (sara, omar)


# ---------------------------------------------------------------- reminders

def test_whatsapp_numbers():
    f = reminders.whatsapp_number
    assert f("01012345678") == "201012345678"
    assert f("+20 101 234 5678") == "201012345678"
    assert f("00201012345678") == "201012345678"
    assert f("1012345678") == "201012345678"
    assert f("0502223344") == ""            # landline
    assert f("01312345678") == ""           # not a mobile prefix
    assert f("") == "" and f(None) == ""
    assert f("+971501234567") == "971501234567"
    assert f("971501234567") == ""          # foreign without + or 00


def test_reminder_list_marks_and_messages(people):
    db, (sara, omar) = people
    tomorrow = TODAY + timedelta(days=1)

    doctor = Doctor(doctor_code="D1", first_name="Hany", last_name="Said")
    db.add(doctor)
    db.commit()

    db.add(Appointment(patient_id=sara.id, doctor_id=doctor.id,
                       appointment_date=datetime.combine(tomorrow, time(10, 30)),
                       duration_minutes=15, status="Scheduled"))
    db.add(Appointment(patient_id=omar.id, doctor_id=doctor.id,
                       appointment_date=datetime.combine(tomorrow, time(9, 0)),
                       duration_minutes=15, status="Scheduled"))
    db.add(Appointment(patient_id=omar.id, doctor_id=doctor.id,
                       appointment_date=datetime.combine(tomorrow, time(8, 0)),
                       duration_minutes=15, status="Cancelled"))
    db.commit()

    items = reminders.reminders_for(db)

    # earliest first; the cancelled one is not listed
    assert [(i["kind"], i["patient"], i["time"]) for i in items] == [
        ("appointment", "Omar Nabil", "09:00"),
        ("appointment", "Sara Ali", "10:30")]

    second, first = items[0], items[1]
    assert "10:30" in first["message"]
    assert f"{tomorrow:%d/%m/%Y}" in first["message"]
    assert first["url"].startswith("https://wa.me/201011111111?text=")
    assert second["number"] == "" and second["url"] == ""     # landline

    assert reminders.mark_sent(db, "appointment", first["ref_id"], tomorrow)
    assert not reminders.mark_sent(db, "appointment", first["ref_id"], tomorrow)

    again = reminders.reminders_for(db)
    assert again[1]["sent"] and again[1]["sent_by"]
    assert not again[0]["sent"]

    reminders.unmark_sent(db, "appointment", first["ref_id"], tomorrow)
    assert not reminders.reminders_for(db)[1]["sent"]


def test_unknown_reminder_kind_is_refused(people):
    db, _ = people
    with pytest.raises(Exception):
        reminders.mark_sent(db, "other", 1, TODAY)


def test_reminder_text_can_be_edited(db, login_as):
    login_as("Administrator")
    reminders.save_templates(db, {"reminder_clinic": "My Clinic"})
    assert reminders.get_templates(db)["reminder_clinic"] == "My Clinic"
    reminders.save_templates(db, {"reminder_clinic": ""})       # back to default
    assert reminders.get_templates(db)["reminder_clinic"] == reminders.DEFAULT_CLINIC


def test_doctor_cannot_send_reminders(db, login_as):
    login_as("Doctor")
    with pytest.raises(Exception):
        reminders.reminders_for(db)


# ---------------------------------------------------------------- archive

def test_archive_and_restore(people):
    db, (sara, omar) = people

    assert archive.archive_patient(db, sara.id, "moved abroad")
    assert not archive.archive_patient(db, sara.id)          # already
    assert archive.archived_ids(db) == {sara.id}
    assert archive.archive_info(db)[sara.id][0] == "moved abroad"

    assert archive.restore_patient(db, sara.id)
    assert archive.archived_ids(db) == set()
    assert not archive.restore_patient(db, sara.id)


def test_archive_needs_permission(people, login_as):
    db, (sara, _o) = people
    login_as("Receptionist")
    with pytest.raises(Exception):
        archive.archive_patient(db, sara.id)
    assert db.query(PatientArchive).count() == 0
