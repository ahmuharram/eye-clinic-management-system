from datetime import date
from decimal import Decimal, InvalidOperation

from backend.database.transaction import db_write
from backend.models.doctor import Doctor
from backend.models.patient import Patient
from backend.models.prescription_item import PrescriptionItem
from backend.models.visit import Visit
from backend.security.authorization import requires, require_permission
from backend.services.audit_service import log_action
from backend.services.patient_service import age_text

# The text fields of a visit (besides complaint, diagnosis, treatment, notes)
TEXT_FIELDS = (
    "history", "examination",
    "va_od", "va_os", "bcva_od", "bcva_os", "ref_od", "ref_os",
)

MAX_TEXT = {"va_od": 40, "va_os": 40, "bcva_od": 40, "bcva_os": 40,
            "ref_od": 60, "ref_os": 60}


def get_patient_visits(
        db,
        patient_id
):

    # Visit history is medical information
    require_permission("visits.view")

    return (
        db.query(Visit)
        .filter(
            Visit.patient_id == patient_id
        )
        .order_by(
            Visit.visit_date.desc()
        )
        .all()
    )


def get_visit(db, visit_id):

    require_permission("visits.view")

    return db.query(Visit).filter(Visit.id == visit_id).first()


def get_visit_items(db, visit_id):

    require_permission("visits.view")

    return (
        db.query(PrescriptionItem)
        .filter(PrescriptionItem.visit_id == visit_id)
        .order_by(PrescriptionItem.position, PrescriptionItem.id)
        .all()
    )


@requires("visits.create")
def get_known_medications(db):

    """Medicine names used before, to suggest while typing."""

    rows = (
        db.query(PrescriptionItem.medication)
        .distinct()
        .order_by(PrescriptionItem.medication)
        .limit(1000)
        .all()
    )

    return [name for (name,) in rows if name]


@requires("visits.create")
def get_doctor_choices(db):

    """(id, "Dr. Name") for the doctor box of the visit form."""

    choices = []

    for doctor in db.query(Doctor).order_by(Doctor.first_name).all():

        if getattr(doctor, "is_active", True) is False:
            continue

        choices.append(
            (doctor.id,
             f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip())
        )

    return choices


def _clean_iop(value):

    text = str(value or "").strip()

    if not text:
        return None

    try:
        number = Decimal(text)
    except InvalidOperation:
        raise ValueError("Eye pressure must be a number (for example 15).")

    if not (0 < number <= 80):
        raise ValueError("Eye pressure must be between 1 and 80 mmHg.")

    return number


def _clean_items(items):

    cleaned = []

    for item in items or []:

        medication = (item.get("medication") or "").strip()

        if not medication:
            continue

        row = {"medication": medication[:150]}

        for key, size in (("dose", 80), ("frequency", 80),
                          ("duration", 80), ("notes", 200)):
            row[key] = (item.get(key) or "").strip()[:size] or None

        cleaned.append(row)

    return cleaned


@requires("visits.create")
@db_write
def create_visit(
        db,
        patient_id,
        complaint="",
        diagnosis="",
        treatment="",
        notes="",
        doctor_id=None,
        follow_up_date=None,
        iop_od=None,
        iop_os=None,
        prescription=None,
        **fields
):

    """
    Save a visit with its examination and prescription.

    `fields` may hold: history, examination, va_od, va_os, bcva_od,
    bcva_os, ref_od, ref_os.
    """

    unknown = set(fields) - set(TEXT_FIELDS)

    if unknown:
        raise ValueError(f"Unknown visit field(s): {sorted(unknown)}")

    if not db.query(Patient.id).filter(Patient.id == patient_id).first():
        raise ValueError("The patient no longer exists.")

    if doctor_id and not db.query(Doctor.id).filter(
            Doctor.id == doctor_id).first():
        raise ValueError("The chosen doctor no longer exists.")

    if follow_up_date and follow_up_date < date.today():
        raise ValueError("The follow-up date cannot be in the past.")

    items = _clean_items(prescription)

    visit = Visit(
        patient_id=patient_id,
        doctor_id=doctor_id or None,
        complaint=(complaint or "").strip(),
        diagnosis=(diagnosis or "").strip(),
        treatment=(treatment or "").strip(),
        notes=(notes or "").strip(),
        follow_up_date=follow_up_date,
        iop_od=_clean_iop(iop_od),
        iop_os=_clean_iop(iop_os),
    )

    for key in TEXT_FIELDS:

        value = (fields.get(key) or "").strip()

        if key in MAX_TEXT:
            value = value[:MAX_TEXT[key]]

        setattr(visit, key, value or None)

    db.add(visit)

    db.flush()

    for position, item in enumerate(items):
        db.add(PrescriptionItem(visit_id=visit.id, position=position, **item))

    log_action(
        db, "VISIT_CREATED", "visit", visit.id,
        f"patient_id={patient_id}, medicines={len(items)}"
    )

    db.commit()

    db.refresh(visit)

    return visit


def get_visit_print_data(db, visit_id):

    """Everything a printed document needs, as plain dictionaries."""

    require_permission("visits.view")

    visit = db.query(Visit).filter(Visit.id == visit_id).first()

    if not visit:
        raise ValueError("The visit no longer exists.")

    patient = visit.patient if hasattr(visit, "patient") and visit.patient \
        else db.query(Patient).filter(Patient.id == visit.patient_id).first()

    doctor = (
        db.query(Doctor).filter(Doctor.id == visit.doctor_id).first()
        if visit.doctor_id else None
    )

    def number(value):
        return "" if value is None else f"{Decimal(value):.1f}"

    return {
        "date": f"{visit.visit_date:%d/%m/%Y}" if visit.visit_date else "",
        "patient": {
            "name": f"{patient.first_name} {patient.last_name or ''}".strip(),
            "code": patient.patient_code,
            "age": age_text(patient.date_of_birth),
            "gender": patient.gender or "",
        },
        "doctor": {
            "name": (
                f"Dr. {doctor.first_name} {doctor.last_name or ''}".strip()
                if doctor else ""
            ),
            "specialty": (
                getattr(doctor, "specialization", None)
                or getattr(doctor, "specialty", None) or ""
            ) if doctor else "",
        },
        "visit": {
            "complaint": visit.complaint, "history": visit.history,
            "examination": visit.examination, "diagnosis": visit.diagnosis,
            "treatment": visit.treatment, "notes": visit.notes,
            "follow_up_date": visit.follow_up_date,
            "va_od": visit.va_od, "va_os": visit.va_os,
            "bcva_od": visit.bcva_od, "bcva_os": visit.bcva_os,
            "iop_od": number(visit.iop_od), "iop_os": number(visit.iop_os),
            "ref_od": visit.ref_od, "ref_os": visit.ref_os,
        },
        "items": [
            {
                "medication": i.medication, "dose": i.dose,
                "frequency": i.frequency, "duration": i.duration,
                "notes": i.notes,
            }
            for i in db.query(PrescriptionItem)
            .filter(PrescriptionItem.visit_id == visit_id)
            .order_by(PrescriptionItem.position, PrescriptionItem.id)
            .all()
        ],
    }
