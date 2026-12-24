from datetime import datetime, timedelta, date

from backend.database.transaction import db_write
from backend.security.authorization import requires
from backend.services.audit_service import log_action

from backend.models.appointment import Appointment
from backend.models.doctor import Doctor
from backend.models.doctor_schedule import (
    DoctorSchedule,
    DoctorTimeOff
)


# ======================================================
# WEEKLY SCHEDULE
# ======================================================

def get_doctor_schedule(db, doctor_id):

    """
    Returns {weekday: DoctorSchedule} for the doctor,
    weekday 0 = Monday ... 6 = Sunday.
    Days without a row are not working days.
    """

    rows = (
        db.query(DoctorSchedule)
        .filter(
            DoctorSchedule.doctor_id == doctor_id
        )
        .all()
    )

    return {row.weekday: row for row in rows}


@requires("schedules.edit")
@db_write
def save_doctor_schedule(
        db,
        doctor_id,
        slot_minutes,
        days
):

    """
    days: list of dicts, one per weekday that has settings:
        {
            "weekday": 0,
            "is_working": True,
            "start_time": time(9, 0),
            "end_time": time(17, 0),
            "break_start": time(13, 0) or None,
            "break_end": time(14, 0) or None
        }
    Weekdays missing from the list are removed
    (the doctor does not work those days).
    """

    doctor = (
        db.query(Doctor)
        .filter(Doctor.id == doctor_id)
        .first()
    )

    if not doctor:
        raise Exception("Doctor not found.")

    if slot_minutes is None or not (5 <= slot_minutes <= 240):
        raise Exception(
            "Slot length must be between 5 and 240 minutes."
        )

    seen = set()

    for day in days:

        weekday = day["weekday"]

        if weekday in seen:
            raise Exception("Duplicate weekday in schedule.")

        seen.add(weekday)

        if day["end_time"] <= day["start_time"]:
            raise Exception(
                "Working hours must end after they start."
            )

        b_start = day.get("break_start")
        b_end = day.get("break_end")

        if (b_start is None) != (b_end is None):
            raise Exception(
                "A break needs both a start and an end time."
            )

        if b_start is not None:

            if (
                b_end <= b_start
                or b_start < day["start_time"]
                or b_end > day["end_time"]
            ):
                raise Exception(
                    "The break must be inside the working hours."
                )

    existing = get_doctor_schedule(db, doctor_id)

    for weekday, row in existing.items():

        if weekday not in seen:
            db.delete(row)

    for day in days:

        row = existing.get(day["weekday"])

        if row is None:

            row = DoctorSchedule(
                doctor_id=doctor_id,
                weekday=day["weekday"]
            )

            db.add(row)

        row.is_working = day.get("is_working", True)
        row.start_time = day["start_time"]
        row.end_time = day["end_time"]
        row.break_start = day.get("break_start")
        row.break_end = day.get("break_end")

    doctor.slot_minutes = slot_minutes

    log_action(
        db, "DOCTOR_SCHEDULE_UPDATED", "doctor", doctor.id,
        doctor.doctor_code
    )

    db.commit()


# ======================================================
# TIME OFF
# ======================================================

def get_doctor_time_off(db, doctor_id):

    return (
        db.query(DoctorTimeOff)
        .filter(
            DoctorTimeOff.doctor_id == doctor_id
        )
        .order_by(
            DoctorTimeOff.start_date.desc()
        )
        .all()
    )


def is_doctor_off(db, doctor_id, day):

    return (
        db.query(DoctorTimeOff)
        .filter(
            DoctorTimeOff.doctor_id == doctor_id,
            DoctorTimeOff.start_date <= day,
            DoctorTimeOff.end_date >= day
        )
        .first()
    ) is not None


@requires("schedules.edit")
@db_write
def add_doctor_time_off(
        db,
        doctor_id,
        start_date,
        end_date,
        reason=""
):

    if end_date < start_date:
        raise Exception(
            "The end date cannot be before the start date."
        )

    # Refuse if the doctor already has booked appointments
    # in that range, so nobody is left with a ghost booking.

    range_start = datetime.combine(start_date, datetime.min.time())

    range_end = datetime.combine(
        end_date + timedelta(days=1),
        datetime.min.time()
    )

    booked = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor_id,
            Appointment.status == "Scheduled",
            Appointment.appointment_date >= range_start,
            Appointment.appointment_date < range_end
        )
        .count()
    )

    if booked:
        raise Exception(
            f"This doctor has {booked} scheduled appointment(s) "
            f"in that period. Cancel or move them first."
        )

    time_off = DoctorTimeOff(
        doctor_id=doctor_id,
        start_date=start_date,
        end_date=end_date,
        reason=(reason or "").strip() or None
    )

    db.add(time_off)

    db.flush()

    log_action(
        db, "DOCTOR_TIME_OFF_ADDED", "doctor", doctor_id,
        f"{start_date} to {end_date}"
    )

    db.commit()

    db.refresh(time_off)

    return time_off


@requires("schedules.edit")
@db_write
def delete_doctor_time_off(db, time_off_id):

    time_off = (
        db.query(DoctorTimeOff)
        .filter(DoctorTimeOff.id == time_off_id)
        .first()
    )

    if not time_off:
        raise Exception("Time off entry not found.")

    log_action(
        db, "DOCTOR_TIME_OFF_DELETED", "doctor", time_off.doctor_id,
        f"{time_off.start_date} to {time_off.end_date}"
    )

    db.delete(time_off)

    db.commit()


# ======================================================
# AVAILABLE SLOTS
# ======================================================

def get_available_slots(db, doctor_id, day):

    """
    Returns the doctor's slots for one date, in order:

        [
            {
                "start": datetime,
                "end": datetime,
                "available": True/False,
                "reason": "" | "Booked" | "Past"
            },
            ...
        ]

    Returns [] if the doctor is inactive, off that day, or
    does not work that weekday. Break time is not listed.
    """

    doctor = (
        db.query(Doctor)
        .filter(Doctor.id == doctor_id)
        .first()
    )

    if not doctor or not doctor.active:
        return []

    if is_doctor_off(db, doctor_id, day):
        return []

    schedule = (
        db.query(DoctorSchedule)
        .filter(
            DoctorSchedule.doctor_id == doctor_id,
            DoctorSchedule.weekday == day.weekday()
        )
        .first()
    )

    if not schedule or not schedule.is_working:
        return []

    slot_length = timedelta(minutes=doctor.slot_minutes)

    day_start = datetime.combine(day, schedule.start_time)
    day_end = datetime.combine(day, schedule.end_time)

    break_start = break_end = None

    if schedule.break_start and schedule.break_end:

        break_start = datetime.combine(day, schedule.break_start)
        break_end = datetime.combine(day, schedule.break_end)

    # Scheduled appointments of this doctor on this day

    booked = (
        db.query(Appointment)
        .filter(
            Appointment.doctor_id == doctor_id,
            Appointment.status == "Scheduled",
            Appointment.appointment_date >= datetime.combine(
                day, datetime.min.time()
            ),
            Appointment.appointment_date < datetime.combine(
                day + timedelta(days=1), datetime.min.time()
            )
        )
        .all()
    )

    booked_ranges = [
        (
            a.appointment_date,
            a.appointment_date + timedelta(minutes=a.duration_minutes)
        )
        for a in booked
    ]

    now = datetime.now()

    slots = []

    current = day_start

    while current + slot_length <= day_end:

        slot_end = current + slot_length

        in_break = (
            break_start is not None
            and current < break_end
            and slot_end > break_start
        )

        if not in_break:

            reason = ""

            if any(
                current < b_end and slot_end > b_start
                for b_start, b_end in booked_ranges
            ):
                reason = "Booked"

            elif current < now:
                reason = "Past"

            slots.append(
                {
                    "start": current,
                    "end": slot_end,
                    "available": reason == "",
                    "reason": reason
                }
            )

        current = slot_end

    return slots


def validate_slot(db, doctor_id, start):

    """
    Raises an Exception unless `start` is a free slot
    in the doctor's schedule. Use it inside create_appointment.
    """

    slots = get_available_slots(db, doctor_id, start.date())

    for slot in slots:

        if slot["start"] == start:

            if slot["available"]:
                return

            raise Exception(
                f"That time slot is not available ({slot['reason']})."
            )

    raise Exception(
        "The doctor does not work at that time, "
        "or is off on that day."
    )