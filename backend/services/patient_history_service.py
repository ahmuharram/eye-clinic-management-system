"""
What a patient has done at the clinic: a summary for the table and a
timeline for the history panel.

Only read access.  The timeline only contains the parts the signed-in
user may see (visits, appointments, invoices).
"""

from datetime import date, datetime

from sqlalchemy import func

from backend.security.authorization import can

from backend.models.appointment import Appointment
from backend.models.billing import Billing
from backend.models.visit import Visit

# Values of the "Type" column
TYPE_NEW = "New"
TYPE_CONSULTATION = "Consultation"

PATIENT_TYPES = [TYPE_NEW, TYPE_CONSULTATION]


def patient_type(consultations):

    if consultations:
        return TYPE_CONSULTATION

    return TYPE_NEW


def _as_datetime(value):

    if value is None:
        return None

    if isinstance(value, datetime):
        return value.replace(tzinfo=None)

    return datetime(value.year, value.month, value.day)


def get_patients_overview(db):

    """
    {patient_id: {"type", "consultations", "last_visit"}}
    for every patient that has any activity.  A consultation is a recorded
    visit or a completed appointment.  Patients missing from the result
    are New.
    """

    overview = {}

    def entry(patient_id):

        return overview.setdefault(
            patient_id,
            {
                "consultations": 0,
                "last_visit": None,
            }
        )

    def add_consultations(rows):

        for patient_id, count, last in rows:

            item = entry(patient_id)
            item["consultations"] += count

            last = _as_datetime(last)

            if last and (
                    item["last_visit"] is None or last > item["last_visit"]
            ):
                item["last_visit"] = last

    add_consultations(
        db.query(
            Visit.patient_id,
            func.count(Visit.id),
            func.max(Visit.visit_date)
        )
        .group_by(Visit.patient_id)
        .all()
    )

    add_consultations(
        db.query(
            Appointment.patient_id,
            func.count(Appointment.id),
            func.max(Appointment.appointment_date)
        )
        .filter(Appointment.status == "Completed")
        .group_by(Appointment.patient_id)
        .all()
    )

    for item in overview.values():

        item["type"] = patient_type(item["consultations"])

    return overview


def get_patient_summary(db, patient_id):

    """The overview of one patient (New with zeros when no activity)."""

    overview = get_patients_overview(db).get(patient_id)

    if overview:
        return overview

    return {
        "type": TYPE_NEW,
        "consultations": 0,
        "last_visit": None,
    }


def get_patient_history(db, patient_id):

    """
    The timeline of a patient, newest first.  Each event is a dict:
    date (datetime), kind, title, details, status.
    """

    events = []

    def add(when, kind, title, details="", status=""):

        events.append(
            {
                "date": _as_datetime(when) or datetime.min,
                "kind": kind,
                "title": title or "",
                "details": details or "",
                "status": status or "",
            }
        )

    if can("visits.view"):

        for visit in (
            db.query(Visit).filter(Visit.patient_id == patient_id).all()
        ):

            parts = []

            if visit.complaint:
                parts.append(f"Complaint: {visit.complaint}")

            if visit.treatment:
                parts.append(f"Treatment: {visit.treatment}")

            add(
                visit.visit_date,
                "Visit",
                visit.diagnosis or visit.complaint or "",
                "  |  ".join(parts)
            )

    if can("appointments"):

        for appointment in (
            db.query(Appointment)
            .filter(Appointment.patient_id == patient_id)
            .all()
        ):

            doctor = appointment.doctor

            add(
                appointment.appointment_date,
                "Appointment",
                (
                    f"Dr. {doctor.first_name} {doctor.last_name}"
                    if doctor else ""
                ),
                appointment.notes,
                appointment.status
            )

    if can("billing"):

        for invoice in (
            db.query(Billing).filter(Billing.patient_id == patient_id).all()
        ):

            add(
                invoice.created_at,
                "Invoice",
                invoice.invoice_number,
                f"{invoice.total_amount or 0:.2f} EGP",
                invoice.payment_status
            )

    events.sort(key=lambda event: event["date"], reverse=True)

    return events