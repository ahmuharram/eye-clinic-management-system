"""
WhatsApp appointment reminders.

No paid service is needed: for every appointment of a chosen day (tomorrow
by default) the program prepares the message and opens WhatsApp (the app or
WhatsApp Web, whichever this PC uses) with the patient's number and the
text already typed. The person only presses Send. The program then notes
that the reminder was sent, so nobody sends it twice.

Every booked (scheduled) appointment of the chosen day is listed.
"""

import re
from datetime import date, datetime, time, timedelta
from urllib.parse import quote

from backend.database.transaction import db_write
from backend.models.appointment import Appointment
from backend.models.batch16 import ReminderLog, ReminderSetting
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.security.authorization import require_permission, requires
from backend.security.session import get_current_user

DEFAULT_CLINIC = "عيادة العيون"

DEFAULT_TEXT = (
    "السلام عليكم {name}\n"
    "نذكّركم بموعدكم في {clinic} يوم {date} الساعة {time}.\n"
    "في حالة عدم القدرة على الحضور برجاء الاتصال بنا لتحديد موعد آخر."
)

KEYS = {
    "reminder_clinic": DEFAULT_CLINIC,
    "reminder_text": DEFAULT_TEXT,
}

PLACEHOLDERS = "{name} {clinic} {date} {time}"

_MOBILE = re.compile(r"^201[0125]\d{8}$")


def whatsapp_number(phone):

    """The number in WhatsApp form (country code, digits only), or ''."""

    text = (phone or "").strip()

    digits = re.sub(r"\D", "", text)

    if not digits:
        return ""

    international = text.startswith("+") or digits.startswith("00")

    if digits.startswith("00"):
        digits = digits[2:]

    if digits.startswith("0") and len(digits) == 11:
        digits = "20" + digits[1:]
    elif len(digits) == 10 and digits.startswith("1"):
        digits = "20" + digits

    if digits.startswith("20"):
        return digits if _MOBILE.match(digits) else ""

    # another country: only when it was written with + or 00
    if international and 8 <= len(digits) <= 15:
        return digits

    return ""


def whatsapp_url(number, text):

    return f"https://wa.me/{number}?text={quote(text, safe='')}"


def get_templates(db):

    require_permission("reminders")

    values = dict(KEYS)

    for row in db.query(ReminderSetting).filter(
            ReminderSetting.key.in_(list(KEYS))):
        if row.value:
            values[row.key] = row.value

    return values


@requires("reminders")
@db_write
def save_templates(db, values):

    for key in KEYS:

        if key not in values:
            continue

        value = (values[key] or "").strip() or KEYS[key]

        row = db.get(ReminderSetting, key)

        if row is None:
            db.add(ReminderSetting(key=key, value=value))
        else:
            row.value = value

    db.commit()


def _text(template, name, clinic, day, at):

    return (template
            .replace("{name}", name)
            .replace("{clinic}", clinic)
            .replace("{date}", f"{day:%d/%m/%Y}")
            .replace("{time}", at or "")).strip()


def reminders_for(db, day=None):

    """Everything to remind for one day, earliest first."""

    require_permission("reminders")

    day = day or date.today() + timedelta(days=1)

    templates = get_templates(db)

    clinic = templates["reminder_clinic"]

    sent = {
        (row.kind, row.ref_id): row
        for row in db.query(ReminderLog).filter(ReminderLog.remind_for == day)
    }

    items = []

    start = datetime.combine(day, time.min)

    for appointment in (
        db.query(Appointment)
        .filter(Appointment.appointment_date >= start,
                Appointment.appointment_date < start + timedelta(days=1),
                Appointment.status == "Scheduled")
        .order_by(Appointment.appointment_date)
    ):
        patient = db.get(Patient, appointment.patient_id)

        if not patient:
            continue

        doctor = db.get(Doctor, appointment.doctor_id) \
            if appointment.doctor_id else None

        items.append(_item(
            "appointment", appointment.id, patient, day,
            f"{appointment.appointment_date:%H:%M}",
            templates["reminder_text"], clinic, sent,
            doctor=(f"{doctor.first_name} {doctor.last_name or ''}".strip()
                    if doctor else "")))

    items.sort(key=lambda item: (item["time"] or "99:99", item["patient"]))

    return items


def _item(kind, ref_id, patient, day, at, template, clinic, sent, doctor=""):

    name = f"{patient.first_name} {patient.last_name or ''}".strip()
    number = whatsapp_number(patient.phone)
    log = sent.get((kind, ref_id))

    message = _text(template, name, clinic, day, at)

    return {
        "kind": kind,
        "ref_id": ref_id,
        "patient": name,
        "phone": patient.phone or "",
        "number": number,
        "time": at,
        "detail": doctor,
        "message": message,
        "url": whatsapp_url(number, message) if number else "",
        "sent": log is not None,
        "sent_by": log.sent_by if log else "",
        "day": day,
    }


@requires("reminders")
@db_write
def mark_sent(db, kind, ref_id, day):

    if kind != "appointment":
        raise Exception("Unknown reminder kind.")

    exists = db.query(ReminderLog).filter(
        ReminderLog.kind == kind, ReminderLog.ref_id == ref_id,
        ReminderLog.remind_for == day).first()

    if exists:
        return False

    db.add(ReminderLog(
        kind=kind, ref_id=ref_id, remind_for=day,
        sent_by=get_current_user().username))

    db.commit()

    return True


@requires("reminders")
@db_write
def unmark_sent(db, kind, ref_id, day):

    db.query(ReminderLog).filter(
        ReminderLog.kind == kind, ReminderLog.ref_id == ref_id,
        ReminderLog.remind_for == day).delete(synchronize_session=False)

    db.commit()
