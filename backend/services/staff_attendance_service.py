"""
Shared reception screen: staff check themselves in and out.

Pick your name, type your PIN (if you have one), press Check In or Check
Out. The person at the PC stays logged in as they were; nobody is logged in
by this. The records are the same as the Accounts page's attendance tab.
"""

import time
from datetime import datetime, timedelta

from backend.database.concurrency import lock
from backend.database.transaction import db_write
from backend.models.accounts import Attendance, Employee
from backend.models.batch18 import EmployeePin
from backend.security.authorization import require_permission, requires
from backend.security.passwords import hash_password, verify_password
from backend.services.audit_service import log_action

MAX_WRONG = 5
WINDOW_SECONDS = 300

_wrong = {}


class StaffError(Exception):
    pass


def _now():

    return datetime.now().astimezone()


def _aware(moment):

    return moment if moment.tzinfo else moment.astimezone()


def _blocked(employee_id):

    recent = [t for t in _wrong.get(employee_id, [])
              if time.time() - t < WINDOW_SECONDS]
    _wrong[employee_id] = recent

    return len(recent) >= MAX_WRONG


def _check_pin(db, employee, pin):

    row = db.get(EmployeePin, employee.id)

    if row is None:
        return  # no PIN set: the name is enough

    if _blocked(employee.id):
        raise StaffError("Too many wrong PINs. Wait a few minutes.")

    if not verify_password(pin or "", row.pin_hash):
        _wrong.setdefault(employee.id, []).append(time.time())
        log_action(db, "ATTENDANCE_BAD_PIN", "employee", employee.id,
                   employee.name)
        db.commit()
        raise StaffError("The PIN is not correct.")

    _wrong.pop(employee.id, None)


def _open_record(db, employee_id):

    return (
        db.query(Attendance)
        .filter(Attendance.employee_id == employee_id,
                Attendance.check_out.is_(None))
        .order_by(Attendance.id.desc()).first())


def minutes_text(minutes):

    return f"{int(minutes) // 60} h {int(minutes) % 60:02d} min"


def list_employees(db):

    require_permission("staff")

    pins = {p.employee_id for p in db.query(EmployeePin).all()}

    return [{"id": e.id, "name": e.name, "has_pin": e.id in pins}
            for e in db.query(Employee).filter(Employee.active.is_(True))
            .order_by(Employee.name)]


@db_write
def punch(db, employee_id, action, pin=""):

    """action: 'in' or 'out'. Returns a message to show."""

    require_permission("staff")

    employee = db.get(Employee, employee_id)

    if not employee or not employee.active:
        raise StaffError("Choose your name first.")

    _check_pin(db, employee, pin)

    lock(db, f"attendance-{employee.id}")

    open_record = _open_record(db, employee.id)
    now = _now()

    if action == "in":
        if open_record:
            raise StaffError(
                f"{employee.name} is already checked in since "
                f"{open_record.check_in:%H:%M}. Check out first.")

        db.add(Attendance(employee_id=employee.id, check_in=now))
        log_action(db, "ATTENDANCE_IN", "employee", employee.id,
                   employee.name + " (reception screen)")
        db.commit()

        return f"{employee.name} checked in at {now:%H:%M}."

    if action == "out":
        if not open_record:
            raise StaffError(f"{employee.name} is not checked in.")

        open_record.check_out = now
        minutes = (now - _aware(open_record.check_in)).total_seconds() / 60
        log_action(db, "ATTENDANCE_OUT", "employee", employee.id,
                   employee.name + " (reception screen)")
        db.commit()

        return (f"{employee.name} checked out at {now:%H:%M}. "
                f"Time in: {minutes_text(minutes)}.")

    raise StaffError("Unknown action.")


def recent_log(db, hours=24):

    """Last day's records plus anyone still checked in."""

    require_permission("staff")

    since = _now() - timedelta(hours=hours)
    now = _now()

    rows = []

    query = (
        db.query(Attendance, Employee)
        .join(Employee, Employee.id == Attendance.employee_id)
        .filter((Attendance.check_in >= since)
                | Attendance.check_out.is_(None)
                | (Attendance.check_out >= since))
        .order_by(Attendance.id.desc()))

    for record, employee in query.all():
        end = record.check_out or now
        rows.append({
            "id": record.id,
            "name": employee.name,
            "check_in": record.check_in,
            "check_out": record.check_out,
            "minutes": (_aware(end) - _aware(record.check_in)
                        ).total_seconds() / 60,
            "present": record.check_out is None,
        })

    return rows


@requires("attendance.pins")
@db_write
def set_pin(db, employee_id, pin):

    employee = db.get(Employee, employee_id)

    if not employee:
        raise StaffError("Employee not found.")

    pin = (pin or "").strip()
    row = db.get(EmployeePin, employee_id)

    if not pin:
        if row:
            db.delete(row)
        log_action(db, "ATTENDANCE_PIN", "employee", employee_id,
                   f"PIN removed for {employee.name}")
    else:
        if len(pin) < 4:
            raise StaffError("The PIN needs at least 4 characters.")

        if row:
            row.pin_hash = hash_password(pin)
        else:
            db.add(EmployeePin(employee_id=employee_id,
                               pin_hash=hash_password(pin)))

        log_action(db, "ATTENDANCE_PIN", "employee", employee_id,
                   f"PIN set for {employee.name}")

    db.commit()
