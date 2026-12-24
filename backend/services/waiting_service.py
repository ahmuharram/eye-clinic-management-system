"""
The waiting room: who has arrived, who is next, who is with the doctor.

Flow of one entry:   Waiting -> In Consultation -> Done
                     Waiting -> Removed   (the patient went away)
                     In Consultation -> Waiting   (called by mistake)

Ticket numbers restart every day. Urgent patients are shown first.
Every state change locks the row, so two computers cannot call the same
patient or finish the same visit twice.
"""

from datetime import date, datetime, time, timedelta, timezone

from backend.database.concurrency import lock
from backend.database.transaction import db_write
from backend.models.appointment import Appointment
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.models.waiting_entry import WaitingEntry
from backend.security.authorization import require_permission, requires
from backend.security.session import get_current_user
from backend.services.audit_service import log_action

WAITING = "Waiting"
IN_CONSULTATION = "In Consultation"
DONE = "Done"
LEFT = "Removed"

ACTIVE_STATUSES = (WAITING, IN_CONSULTATION)

REASONS = ("Consultation", "Follow-up", "Procedure", "Other")


def _now():

    return datetime.now(timezone.utc)


def _aware(moment):

    if moment is None:
        return None

    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def minutes_between(start, end=None):

    start = _aware(start)

    if start is None:
        return 0

    return max(int(((end or _now()) - start).total_seconds() // 60), 0)


def _who():

    return getattr(get_current_user(), "username", None)


def _ticket_text(entry):

    return f"T-{entry.ticket_number:03d}"


def _entry(db, entry_id):

    entry = (
        db.query(WaitingEntry)
        .filter(WaitingEntry.id == entry_id)
        .with_for_update()
        .first()
    )

    if not entry:
        raise Exception("This patient is no longer in the queue.")

    return entry


def _name(patient):

    return f"{patient.first_name} {patient.last_name or ''}".strip()


# ----------------------------------------------------------
# Actions
# ----------------------------------------------------------

def get_today_appointment(db, patient_id):

    """The patient's next scheduled appointment today, or None."""

    require_permission("waiting")

    start = datetime.combine(date.today(), time.min)

    return (
        db.query(Appointment)
        .filter(
            Appointment.patient_id == patient_id,
            Appointment.appointment_date >= start,
            Appointment.appointment_date < start + timedelta(days=1),
            Appointment.status == "Scheduled",
        )
        .order_by(Appointment.appointment_date)
        .first()
    )


def get_expected_today(db):

    """
    Today's scheduled appointments whose patient has not been checked in
    yet, earliest first. Click one to check the patient in.
    """

    require_permission("waiting")

    start = datetime.combine(date.today(), time.min)

    busy_appointments = {
        row[0] for row in db.query(WaitingEntry.appointment_id).filter(
            WaitingEntry.appointment_id.isnot(None),
            WaitingEntry.status.in_(ACTIVE_STATUSES),
        )
    }

    busy_patients = {
        row[0] for row in db.query(WaitingEntry.patient_id).filter(
            WaitingEntry.status.in_(ACTIVE_STATUSES),
        )
    }

    appointments = (
        db.query(Appointment)
        .filter(
            Appointment.appointment_date >= start,
            Appointment.appointment_date < start + timedelta(days=1),
            Appointment.status == "Scheduled",
        )
        .order_by(Appointment.appointment_date)
        .all()
    )

    rows = []

    for appointment in appointments:

        if appointment.id in busy_appointments \
                or appointment.patient_id in busy_patients:
            continue

        patient = db.get(Patient, appointment.patient_id)
        doctor = db.get(Doctor, appointment.doctor_id) \
            if appointment.doctor_id else None

        rows.append({
            "appointment_id": appointment.id,
            "patient_id": appointment.patient_id,
            "patient": _name(patient) if patient else "?",
            "patient_code": patient.patient_code if patient else "",
            "doctor_id": appointment.doctor_id,
            "doctor": (f"Dr. {doctor.first_name} {doctor.last_name}"
                       if doctor else ""),
            "time": appointment.appointment_date,
            "note": getattr(appointment, "notes", None) or "",
        })

    return rows


@requires("waiting.checkin")
def check_in_appointment(db, appointment_id, reason="Consultation"):

    """Checks in the patient of a scheduled appointment with one click."""

    appointment = db.get(Appointment, appointment_id)

    if not appointment:
        raise Exception("This appointment no longer exists.")

    if appointment.status != "Scheduled":
        raise Exception(
            f"This appointment is already {appointment.status.lower()}."
        )

    return check_in(
        db,
        appointment.patient_id,
        doctor_id=appointment.doctor_id,
        appointment_id=appointment.id,
        reason=reason,
    )


@requires("waiting.checkin")
@db_write
def check_in(db, patient_id, doctor_id=None, appointment_id=None,
             reason="Consultation", urgent=False, note=""):

    patient = db.get(Patient, patient_id)

    if not patient:
        raise Exception("Choose a patient first.")

    if reason not in REASONS:
        reason = "Consultation"

    if doctor_id is not None and not db.get(Doctor, doctor_id):
        raise Exception("The chosen doctor no longer exists.")

    lock(db, "waiting_ticket")

    already = (
        db.query(WaitingEntry)
        .filter(
            WaitingEntry.patient_id == patient_id,
            WaitingEntry.status.in_(ACTIVE_STATUSES),
        )
        .first()
    )

    if already:
        raise Exception(
            f"{_name(patient)} is already in the waiting room "
            f"({_ticket_text(already)}, {already.status})."
        )

    today = date.today()

    last = (
        db.query(WaitingEntry.ticket_number)
        .filter(WaitingEntry.queue_date == today)
        .order_by(WaitingEntry.ticket_number.desc())
        .first()
    )

    entry = WaitingEntry(
        queue_date=today,
        ticket_number=(last[0] if last else 0) + 1,
        patient_id=patient_id,
        doctor_id=doctor_id,
        appointment_id=appointment_id,
        status=WAITING,
        urgent=bool(urgent),
        reason=reason,
        note=(note or "").strip()[:200] or None,
        arrived_at=_now(),
        created_by=_who(),
    )

    db.add(entry)
    db.flush()

    log_action(
        db, "QUEUE_CHECK_IN", "waiting_room", entry.id,
        f"{_ticket_text(entry)} {patient.patient_code}"
        + (" URGENT" if urgent else "")
    )

    db.commit()
    db.refresh(entry)

    return entry


@requires("waiting.serve")
@db_write
def call_in(db, entry_id, doctor_id=None):

    """The patient goes in to the doctor."""

    entry = _entry(db, entry_id)

    if entry.status != WAITING:
        raise Exception(
            f"This patient is not waiting any more ({entry.status})."
        )

    doctor_id = doctor_id or entry.doctor_id

    if doctor_id is None:
        raise Exception("Choose which doctor is seeing this patient.")

    busy = (
        db.query(WaitingEntry)
        .filter(
            WaitingEntry.doctor_id == doctor_id,
            WaitingEntry.status == IN_CONSULTATION,
            WaitingEntry.id != entry.id,
        )
        .first()
    )

    if busy:
        raise Exception(
            f"This doctor is still with {_ticket_text(busy)}. "
            "Finish that consultation first."
        )

    entry.doctor_id = doctor_id
    entry.status = IN_CONSULTATION
    entry.started_at = _now()

    log_action(db, "QUEUE_CALLED", "waiting_room", entry.id,
               _ticket_text(entry))

    db.commit()
    db.refresh(entry)

    return entry


@requires("waiting.serve")
@db_write
def finish(db, entry_id):

    entry = _entry(db, entry_id)

    if entry.status != IN_CONSULTATION:
        raise Exception("Only a patient who is with the doctor can be finished.")

    entry.status = DONE
    entry.finished_at = _now()

    if entry.appointment_id:

        appointment = db.get(Appointment, entry.appointment_id)

        if appointment and appointment.status == "Scheduled":
            appointment.status = "Completed"

    log_action(db, "QUEUE_FINISHED", "waiting_room", entry.id,
               _ticket_text(entry))

    db.commit()
    db.refresh(entry)

    return entry


@requires("waiting.serve")
@db_write
def back_to_waiting(db, entry_id):

    """Called in by mistake: the patient goes back to waiting."""

    entry = _entry(db, entry_id)

    if entry.status != IN_CONSULTATION:
        raise Exception("This patient is not with the doctor.")

    entry.status = WAITING
    entry.started_at = None

    log_action(db, "QUEUE_RETURNED", "waiting_room", entry.id,
               _ticket_text(entry))

    db.commit()
    db.refresh(entry)

    return entry


@requires("waiting.checkin")
@db_write
def leave_queue(db, entry_id, reason=""):

    """The patient left or does not want to wait."""

    entry = _entry(db, entry_id)

    if entry.status != WAITING:
        raise Exception("Only a waiting patient can be removed.")

    entry.status = LEFT
    entry.finished_at = _now()

    if reason and reason.strip():
        entry.note = reason.strip()[:200]

    log_action(db, "QUEUE_LEFT", "waiting_room", entry.id,
               f"{_ticket_text(entry)} {(reason or '').strip()[:60]}")

    db.commit()
    db.refresh(entry)

    return entry


@requires("waiting.checkin", "waiting.serve")
@db_write
def set_urgent(db, entry_id, urgent):

    entry = _entry(db, entry_id)

    if entry.status != WAITING:
        raise Exception("Only a waiting patient can be marked urgent.")

    entry.urgent = bool(urgent)

    log_action(db, "QUEUE_URGENT", "waiting_room", entry.id,
               f"{_ticket_text(entry)} {'urgent' if urgent else 'normal'}")

    db.commit()

    return entry


@requires("waiting.checkin", "waiting.serve")
@db_write
def assign_doctor(db, entry_id, doctor_id):

    entry = _entry(db, entry_id)

    if entry.status != WAITING:
        raise Exception("The doctor can only be changed while waiting.")

    if doctor_id is not None and not db.get(Doctor, doctor_id):
        raise Exception("The chosen doctor no longer exists.")

    entry.doctor_id = doctor_id

    log_action(db, "QUEUE_DOCTOR", "waiting_room", entry.id,
               _ticket_text(entry))

    db.commit()

    return entry


# ----------------------------------------------------------
# Reading
# ----------------------------------------------------------

def get_queue(db, doctor_id=None, include_finished=False, day=None):

    """
    Rows for the queue screen, in the order patients will be seen:
    those with the doctor, then urgent, then by arrival.
    """

    require_permission("waiting")

    day = day or date.today()

    query = (
        db.query(WaitingEntry, Patient, Doctor)
        .join(Patient, Patient.id == WaitingEntry.patient_id)
        .outerjoin(Doctor, Doctor.id == WaitingEntry.doctor_id)
        .filter(WaitingEntry.queue_date == day)
    )

    if not include_finished:
        query = query.filter(WaitingEntry.status.in_(ACTIVE_STATUSES))

    if doctor_id is not None:
        # a doctor sees their own patients and those not yet assigned
        query = query.filter(
            (WaitingEntry.doctor_id == doctor_id)
            | (WaitingEntry.doctor_id.is_(None))
        )

    rows = []

    for entry, patient, doctor in query.all():

        end = entry.started_at if entry.status != WAITING else None

        if entry.status in (DONE, LEFT):
            end = entry.started_at or entry.finished_at

        rows.append({
            "id": entry.id,
            "ticket": entry.ticket_number,
            "ticket_text": _ticket_text(entry),
            "patient_id": patient.id,
            "patient": _name(patient),
            "patient_code": patient.patient_code,
            "doctor_id": entry.doctor_id,
            "doctor": (f"Dr. {doctor.first_name} {doctor.last_name}"
                       if doctor else ""),
            "status": entry.status,
            "urgent": bool(entry.urgent),
            "reason": entry.reason or "",
            "note": entry.note or "",
            "arrived_at": _aware(entry.arrived_at),
            "waited": minutes_between(entry.arrived_at, _aware(end)),
        })

    order = {IN_CONSULTATION: 0, WAITING: 1, DONE: 2, LEFT: 3}

    rows.sort(key=lambda r: (
        order[r["status"]],
        not r["urgent"] if r["status"] == WAITING else False,
        r["ticket"],
    ))

    return rows


def get_queue_stats(db, day=None):

    require_permission("waiting")

    day = day or date.today()

    entries = (
        db.query(WaitingEntry)
        .filter(WaitingEntry.queue_date == day)
        .all()
    )

    waiting = [e for e in entries if e.status == WAITING]

    started = [e for e in entries if e.started_at]

    return {
        "waiting": len(waiting),
        "in_consultation": sum(
            1 for e in entries if e.status == IN_CONSULTATION),
        "seen": sum(1 for e in entries if e.status == DONE),
        "longest_wait": max(
            (minutes_between(e.arrived_at) for e in waiting), default=0),
        "average_wait": (
            round(sum(minutes_between(e.arrived_at, _aware(e.started_at))
                      for e in started) / len(started))
            if started else 0
        ),
    }


def count_waiting(db):

    """Patients waiting now (for the dashboard card)."""

    return (
        db.query(WaitingEntry)
        .filter(
            WaitingEntry.queue_date == date.today(),
            WaitingEntry.status == WAITING,
        )
        .count()
    )
