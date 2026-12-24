from backend.database.concurrency import lock
from backend.database.transaction import db_write
from backend.security.authorization import requires
from backend.services.audit_service import log_action
from datetime import date
from datetime import timedelta
from sqlalchemy import Date, or_
from backend.models.appointment import Appointment
from backend.services.schedule_service import validate_slot


APPOINTMENT_TYPES = ("Consultation", "Follow-up")

# Longest appointment we expect. Used only to keep the conflict query
# small: appointments that started more than this long before the new
# one cannot overlap it.
MAX_APPOINTMENT_HOURS = 24


def check_conflicts(
        db,
        doctor_id,
        patient_id,
        start,
        end,
        exclude_id=None
):

    """
    Raise an Exception if the doctor or the patient already has a
    scheduled appointment that overlaps start..end.

    exclude_id: an appointment to ignore (the one being changed).
    """

    candidates = (
        db.query(Appointment)
        .filter(
            Appointment.status == "Scheduled",
            Appointment.appointment_date < end,
            Appointment.appointment_date > start - timedelta(
                hours=MAX_APPOINTMENT_HOURS
            ),
            or_(
                Appointment.doctor_id == doctor_id,
                Appointment.patient_id == patient_id
            )
        )
    )

    if exclude_id is not None:

        candidates = candidates.filter(
            Appointment.id != exclude_id
        )

    doctor_busy = False
    patient_busy = False

    for existing in candidates.all():

        existing_start = existing.appointment_date

        existing_end = (
            existing_start +
            timedelta(minutes=existing.duration_minutes)
        )

        if not (start < existing_end and end > existing_start):
            continue

        if existing.doctor_id == doctor_id:
            doctor_busy = True

        if existing.patient_id == patient_id:
            patient_busy = True

    if doctor_busy:
        raise Exception(
            "This doctor already has an appointment during this time."
        )

    if patient_busy:
        raise Exception(
            "This patient already has an appointment during this time."
        )


@requires("appointments.create")
@db_write
def create_appointment(
        db,
        patient_id,
        doctor_id,
        appointment_date,
        duration_minutes,
        notes,
        appointment_type="Consultation"
):
    if appointment_type not in APPOINTMENT_TYPES:
        raise Exception("Choose Consultation or Follow-up.")

    if duration_minutes is None or duration_minutes <= 0:
        raise Exception(
            "Duration must be greater than zero."
        )

    # ----------------------------
    # Two receptionists booking at the same moment take turns, so the
    # same doctor or patient cannot be booked twice at the same time.
    # (Always in this order, so they cannot block each other.)
    # ----------------------------

    lock(db, f"appointments:doctor:{doctor_id}")
    lock(db, f"appointments:patient:{patient_id}")

    # ----------------------------
    # Must be a free slot in the doctor's schedule
    # ----------------------------

    validate_slot(db, doctor_id, appointment_date)

    # ----------------------------
    # Doctor / patient conflicts
    # ----------------------------

    check_conflicts(
        db,
        doctor_id,
        patient_id,
        appointment_date,
        appointment_date + timedelta(minutes=duration_minutes)
    )

    appointment = Appointment(
        patient_id=patient_id,
        doctor_id=doctor_id,
        appointment_date=appointment_date,
        duration_minutes=duration_minutes,
        notes=notes,
        appointment_type=appointment_type,
        status="Scheduled"
    )

    db.add(appointment)

    db.flush()

    log_action(
        db, "APPOINTMENT_CREATED", "appointment", appointment.id,
        f"patient_id={patient_id} doctor_id={doctor_id} "
        f"at {appointment_date}"
    )

    db.commit()

    db.refresh(appointment)

    return appointment


def get_all_appointments(db):

    return (
        db.query(Appointment)
        .order_by(
            Appointment.appointment_date.desc()
        )
        .all()
    )


def get_appointment_by_id(
        db,
        appointment_id
):

    return (
        db.query(Appointment)
        .filter(
            Appointment.id == appointment_id
        )
        .first()
    )


@requires("appointments.edit")
@db_write
def update_appointment(
        db,
        appointment_id,
        status,
        notes,
        appointment_type=None
):

    if appointment_type is not None \
            and appointment_type not in APPOINTMENT_TYPES:
        raise Exception("Choose Consultation or Follow-up.")

    appointment = get_appointment_by_id(
        db,
        appointment_id
    )

    if not appointment:
        raise Exception(
            "Appointment not found."
        )

    old_status = appointment.status

    # Putting a cancelled / completed appointment back to "Scheduled"
    # takes its time slot again, so make sure nobody else has it now.
    if status == "Scheduled" and old_status != "Scheduled":

        lock(db, f"appointments:doctor:{appointment.doctor_id}")
        lock(db, f"appointments:patient:{appointment.patient_id}")

        check_conflicts(
            db,
            appointment.doctor_id,
            appointment.patient_id,
            appointment.appointment_date,
            appointment.appointment_date + timedelta(
                minutes=appointment.duration_minutes
            ),
            exclude_id=appointment.id
        )

    appointment.status = status
    appointment.notes = notes

    if appointment_type is not None:
        appointment.appointment_type = appointment_type

    log_action(
        db, "APPOINTMENT_UPDATED", "appointment", appointment.id,
        f"status {old_status}->{status}"
    )

    db.commit()

    db.refresh(appointment)

    return appointment


@requires("appointments.delete")
@db_write
def delete_appointment(
        db,
        appointment_id
):

    appointment = get_appointment_by_id(
        db,
        appointment_id
    )

    if not appointment:
        raise Exception(
            "Appointment not found."
        )

    log_action(
        db, "APPOINTMENT_DELETED", "appointment", appointment.id,
        f"patient_id={appointment.patient_id}"
    )

    db.delete(appointment)

    db.commit()


def get_todays_appointments(db):

    return (
        db.query(Appointment)
        .filter(
            Appointment.appointment_date.cast(Date)
            == date.today()
        )
        .all()
    )


def get_patient_appointments(
        db,
        patient_id
):

    return (
        db.query(Appointment)
        .filter(
            Appointment.patient_id == patient_id
        )
        .order_by(
            Appointment.appointment_date.desc()
        )
        .all()
    )


def get_doctor_appointments(
        db,
        doctor_id
):

    return (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor_id
        )
        .order_by(
            Appointment.appointment_date.desc()
        )
        .all()
    )
