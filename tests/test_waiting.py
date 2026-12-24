from datetime import date, datetime, timedelta

import pytest

from backend.models.appointment import Appointment
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.models.waiting_entry import WaitingEntry
from backend.services.waiting_service import (
    assign_doctor,
    back_to_waiting,
    call_in,
    check_in,
    finish,
    get_queue,
    get_queue_stats,
    get_today_appointment,
    leave_queue,
    set_urgent,
)


@pytest.fixture()
def clinic(db, login_as):
    login_as("Administrator")

    patients = []

    for i in range(3):
        patient = Patient(
            patient_code=f"P{i}", first_name=f"Pat{i}", last_name="X",
            phone=str(i))
        db.add(patient)
        patients.append(patient)

    doctors = []

    for i in range(2):
        doctor = Doctor(
            doctor_code=f"D{i}", first_name=f"Doc{i}", last_name="Y",
            specialty="Eye", phone=str(i), email=f"d{i}@x.com", active=True)
        db.add(doctor)
        doctors.append(doctor)

    db.commit()

    return db, patients, doctors


def names(db, **kw):
    return [r["patient"] for r in get_queue(db, **kw)]


def test_tickets_count_up_each_day(clinic):
    db, p, d = clinic

    first = check_in(db, p[0].id)
    second = check_in(db, p[1].id)

    assert (first.ticket_number, second.ticket_number) == (1, 2)

    # a new day starts again at 1
    for entry in db.query(WaitingEntry).all():
        entry.queue_date = date.today() - timedelta(days=1)
        entry.status = "Done"
    db.commit()

    assert check_in(db, p[2].id).ticket_number == 1


def test_a_patient_cannot_be_queued_twice(clinic):
    db, p, d = clinic

    check_in(db, p[0].id)

    with pytest.raises(Exception, match="already in the waiting room"):
        check_in(db, p[0].id)


def test_unknown_patient_and_doctor_refused(clinic):
    db, p, d = clinic

    with pytest.raises(Exception, match="patient"):
        check_in(db, 99999)

    with pytest.raises(Exception, match="doctor"):
        check_in(db, p[0].id, doctor_id=99999)


def test_urgent_patients_go_first_then_arrival_order(clinic):
    db, p, d = clinic

    check_in(db, p[0].id)
    check_in(db, p[1].id)
    urgent = check_in(db, p[2].id, urgent=True)

    assert names(db) == ["Pat2 X", "Pat0 X", "Pat1 X"]

    set_urgent(db, urgent.id, False)

    assert names(db) == ["Pat0 X", "Pat1 X", "Pat2 X"]


def test_full_visit_flow(clinic):
    db, p, d = clinic

    entry = check_in(db, p[0].id, doctor_id=d[0].id)

    call_in(db, entry.id)
    assert get_queue(db)[0]["status"] == "In Consultation"

    finish(db, entry.id)

    assert get_queue(db) == []
    assert get_queue(db, include_finished=True)[0]["status"] == "Done"

    # the patient can queue again later the same day
    assert check_in(db, p[0].id).ticket_number == 2


def test_call_needs_a_doctor(clinic):
    db, p, d = clinic

    entry = check_in(db, p[0].id)

    with pytest.raises(Exception, match="which doctor"):
        call_in(db, entry.id)

    call_in(db, entry.id, doctor_id=d[1].id)

    assert get_queue(db)[0]["doctor"] == "Dr. Doc1 Y"


def test_a_doctor_sees_one_patient_at_a_time(clinic):
    db, p, d = clinic

    a = check_in(db, p[0].id, doctor_id=d[0].id)
    b = check_in(db, p[1].id, doctor_id=d[0].id)

    call_in(db, a.id)

    with pytest.raises(Exception, match="still with"):
        call_in(db, b.id)

    finish(db, a.id)
    call_in(db, b.id)


def test_calling_twice_is_refused(clinic):
    db, p, d = clinic

    entry = check_in(db, p[0].id, doctor_id=d[0].id)
    call_in(db, entry.id)

    with pytest.raises(Exception, match="not waiting"):
        call_in(db, entry.id)


def test_finish_only_when_with_doctor(clinic):
    db, p, d = clinic

    entry = check_in(db, p[0].id, doctor_id=d[0].id)

    with pytest.raises(Exception, match="with the doctor"):
        finish(db, entry.id)


def test_called_by_mistake_goes_back(clinic):
    db, p, d = clinic

    entry = check_in(db, p[0].id, doctor_id=d[0].id)
    call_in(db, entry.id)
    back_to_waiting(db, entry.id)

    assert get_queue(db)[0]["status"] == "Waiting"


def test_leaving_removes_from_queue(clinic):
    db, p, d = clinic

    entry = check_in(db, p[0].id)
    leave_queue(db, entry.id, "Had to go")

    assert get_queue(db) == []
    assert get_queue(db, include_finished=True)[0]["status"] == "Removed"

    with pytest.raises(Exception, match="waiting patient"):
        leave_queue(db, entry.id)


def test_doctor_filter_shows_own_and_unassigned(clinic):
    db, p, d = clinic

    check_in(db, p[0].id, doctor_id=d[0].id)
    check_in(db, p[1].id, doctor_id=d[1].id)
    check_in(db, p[2].id)

    assert sorted(names(db, doctor_id=d[0].id)) == ["Pat0 X", "Pat2 X"]


def test_assign_doctor(clinic):
    db, p, d = clinic

    entry = check_in(db, p[0].id)
    assign_doctor(db, entry.id, d[1].id)

    assert get_queue(db)[0]["doctor_id"] == d[1].id


def test_finishing_completes_the_linked_appointment(clinic):
    db, p, d = clinic

    appointment = Appointment(
        patient_id=p[0].id, doctor_id=d[0].id,
        appointment_date=datetime.now(), duration_minutes=20,
        status="Scheduled")
    db.add(appointment)
    db.commit()

    assert get_today_appointment(db, p[0].id).id == appointment.id

    entry = check_in(db, p[0].id, doctor_id=d[0].id,
                     appointment_id=appointment.id)
    call_in(db, entry.id)
    finish(db, entry.id)

    db.refresh(appointment)

    assert appointment.status == "Completed"


def test_stats(clinic):
    db, p, d = clinic

    a = check_in(db, p[0].id, doctor_id=d[0].id)
    check_in(db, p[1].id)
    call_in(db, a.id)

    stats = get_queue_stats(db)

    assert stats["waiting"] == 1
    assert stats["in_consultation"] == 1
    assert stats["seen"] == 0

    finish(db, a.id)

    assert get_queue_stats(db)["seen"] == 1


def test_roles(clinic, login_as):
    db, p, d = clinic

    entry = check_in(db, p[0].id, doctor_id=d[0].id)

    login_as("Doctor")
    call_in(db, entry.id)                  # a doctor can call patients
    with pytest.raises(Exception):
        check_in(db, p[1].id)              # but not check them in

    login_as("Receptionist")
    check_in(db, p[1].id)

    login_as("Accountant")
    with pytest.raises(Exception):
        get_queue(db)
