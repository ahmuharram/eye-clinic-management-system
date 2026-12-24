from backend.database.transaction import db_write
from backend.security.authorization import requires
from backend.services.audit_service import log_action

import re
from datetime import date

from sqlalchemy import func, or_

from backend.models.appointment import Appointment
from backend.models.billing import Billing
from backend.models.patient import Patient
from backend.models.visit import Visit


class DuplicateNationalIdError(ValueError):

    """The national ID already belongs to another patient."""

    def __init__(self, patient):

        self.patient_id = patient.id
        self.patient_code = patient.patient_code
        self.patient_name = (
            f"{patient.first_name} {patient.last_name or ''}".strip()
        )

        super().__init__(
            f"National ID already exists "
            f"({self.patient_name}, {self.patient_code})."
        )


# ----------------------------------------------------
# National ID helpers
# ----------------------------------------------------

_ARABIC_DIGITS = str.maketrans(
    "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹",
    "01234567890123456789"
)

# Governorate codes used in Egyptian national IDs (88 = born abroad)
_GOVERNORATES = set(range(1, 36)) | {88}


def normalize_national_id(national_id):

    """Strip spaces and turn Arabic digits into 0-9."""

    return (national_id or "").translate(_ARABIC_DIGITS).strip()


def parse_national_id(national_id, today=None):

    """
    Decode a 14-digit Egyptian national ID.

    Returns {"date_of_birth": date, "gender": "Male"/"Female"} or None
    when the number is not a valid 14-digit Egyptian ID (other kinds of ID
    are fine, they are simply not decoded).

        2 98 05 14 01 1234 5
        | |  |  |  |  |    '- check digit (not verified)
        | |  |  |  |  '- serial; the digit before the check digit is odd
        | |  |  |  |     for male, even for female
        | |  |  |  '- governorate
        | |  |  '- day        | |  '- month      | '- year
        '- century: 2 = 1900s, 3 = 2000s
    """

    number = normalize_national_id(national_id)

    if not re.fullmatch(r"[23]\d{13}", number):
        return None

    century = 1900 if number[0] == "2" else 2000

    try:
        born = date(
            century + int(number[1:3]),
            int(number[3:5]),
            int(number[5:7])
        )

    except ValueError:
        return None

    if born > (today or date.today()):
        return None

    if int(number[7:9]) not in _GOVERNORATES:
        return None

    return {
        "date_of_birth": born,
        "gender": "Male" if int(number[12]) % 2 else "Female"
    }


def national_id_mismatches(national_id, date_of_birth, gender):

    """
    Texts describing where a valid 14-digit ID disagrees with the date
    of birth or gender that were entered. Empty list = nothing to warn
    about (also when the ID is not a 14-digit Egyptian ID).
    """

    decoded = parse_national_id(national_id)

    if not decoded:
        return []

    problems = []

    if date_of_birth and date_of_birth != decoded["date_of_birth"]:
        problems.append(
            f"date of birth {decoded['date_of_birth']:%d/%m/%Y}"
        )

    if gender and gender != decoded["gender"]:
        problems.append(f"gender {decoded['gender']}")

    return problems


@requires("patients", "patients.create", "patients.edit")
def find_patient_by_national_id(db, national_id, exclude_id=None):

    """The patient who already has this national ID, or None."""

    national_id = normalize_national_id(national_id)

    if not national_id:
        return None

    query = db.query(Patient).filter(
        func.lower(Patient.national_id) == national_id.lower()
    )

    if exclude_id is not None:
        query = query.filter(Patient.id != exclude_id)

    return query.first()


def get_patient_by_code(db, patient_code):
    return (
        db.query(Patient)
        .filter(Patient.patient_code == patient_code)
        .first()
    )


def get_all_patients(db):
    return (
        db.query(Patient)
        .order_by(Patient.id.desc())
        .all()
    )


def search_patients(db, search_text):

    return (
        db.query(Patient)
        .filter(
            or_(
                Patient.patient_code.ilike(f"%{search_text}%"),
                Patient.first_name.ilike(f"%{search_text}%"),
                Patient.last_name.ilike(f"%{search_text}%"),
                Patient.phone.ilike(f"%{search_text}%"),
                Patient.national_id.ilike(f"%{search_text}%")
            )
        )
        .all()
    )


# ----------------------------------------------------
# Validation
# ----------------------------------------------------

def validate_patient(
        db,
        first_name,
        last_name,
        phone,
        national_id,
        patient_id=None
):

    first_name = first_name.strip()
    last_name = (last_name or "").strip()
    phone = phone.strip()
    national_id = normalize_national_id(national_id)

    if not first_name:
        raise ValueError(
            "First name is required."
        )

    # The last name is optional: only the first name is required.

    if not phone.isdigit():
        raise ValueError(
            "Phone number must contain digits only."
        )

    if not (8 <= len(phone) <= 15):
        raise ValueError(
            "Phone number must be between 8 and 15 digits."
        )

    # The national ID is required and can only belong to one patient.

    if not national_id:
        raise ValueError(
            "National ID is required."
        )

    if not re.fullmatch(
            r"[A-Za-z0-9]{7,15}",
            national_id
    ):
        raise ValueError(
            "National ID must be 7–15 letters or numbers."
        )

    existing = (
        db.query(Patient)
        .filter(
            func.lower(Patient.national_id) == national_id.lower()
        )
        .first()
    )

    if existing and existing.id != patient_id:
        raise DuplicateNationalIdError(existing)


# ----------------------------------------------------
# Age
# ----------------------------------------------------

def calculate_age(date_of_birth, today=None):

    """
    Returns (number, unit) with unit "year", "month" or "day", or None
    when the date of birth is not known.  The age is never stored, so it
    is always right.
    """

    if not date_of_birth:
        return None

    today = today or date.today()

    if date_of_birth > today:
        return None

    years = today.year - date_of_birth.year

    if (today.month, today.day) < (date_of_birth.month, date_of_birth.day):
        years -= 1

    if years >= 1:
        return years, "year"

    months = (
        (today.year - date_of_birth.year) * 12
        + today.month - date_of_birth.month
    )

    if today.day < date_of_birth.day:
        months -= 1

    if months >= 1:
        return months, "month"

    return (today - date_of_birth).days, "day"


def age_text(date_of_birth, today=None):

    """For example "34 years", "1 year", "8 months", "12 days" or ""."""

    age = calculate_age(date_of_birth, today)

    if not age:
        return ""

    number, unit = age

    return f"{number} {unit}" + ("" if number == 1 else "s")


# ----------------------------------------------------
# Medical information
# ----------------------------------------------------

BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]

MEDICAL_TEXT_FIELDS = (
    "allergies",
    "chronic_conditions",
    "current_medications",
    "emergency_contact_name",
)


def clean_medical(medical):

    """
    Checks the optional medical fields and returns them cleaned:
    weight_kg, height_cm, blood_type, allergies, chronic_conditions,
    current_medications, emergency_contact_name, emergency_contact_phone.
    Anything left empty becomes None.
    """

    medical = medical or {}

    weight = medical.get("weight_kg")
    height = medical.get("height_cm")

    if weight is not None and not (1 <= float(weight) <= 500):
        raise ValueError("Weight must be between 1 and 500 kg.")

    if height is not None and not (30 <= float(height) <= 260):
        raise ValueError("Height must be between 30 and 260 cm.")

    blood_type = (medical.get("blood_type") or "").strip()

    if blood_type and blood_type not in BLOOD_TYPES:
        raise ValueError("Blood type is not valid.")

    cleaned = {
        "weight_kg": float(weight) if weight is not None else None,
        "height_cm": float(height) if height is not None else None,
        "blood_type": blood_type or None,
    }

    for name in MEDICAL_TEXT_FIELDS:
        cleaned[name] = (medical.get(name) or "").strip() or None

    emergency_phone = (
        medical.get("emergency_contact_phone") or ""
    ).strip()

    if emergency_phone:

        if not emergency_phone.isdigit() or not (
                8 <= len(emergency_phone) <= 15
        ):
            raise ValueError(
                "Emergency contact phone must be 8 to 15 digits."
            )

    cleaned["emergency_contact_phone"] = emergency_phone or None

    return cleaned


# ----------------------------------------------------
# Patient Code Generator
# ----------------------------------------------------

def generate_patient_code(db):

    last_patient = (
        db.query(Patient)
        .order_by(Patient.id.desc())
        .first()
    )

    if last_patient:

        try:
            last_number = int(
                last_patient.patient_code.split("-")[1]
            )

        except Exception:
            last_number = last_patient.id

    else:
        last_number = 0

    return f"PAT-{last_number + 1:06d}"


# ----------------------------------------------------
# Create
# ----------------------------------------------------

@requires("patients.create")
@db_write
def create_patient(
        db,
        first_name,
        last_name,
        phone,
        national_id,
        gender,
        date_of_birth,
        address,
        notes,
        medical=None
):

    validate_patient(
        db,
        first_name,
        last_name,
        phone,
        national_id
    )

    medical = clean_medical(medical)

    patient = Patient(
        patient_code="",
        first_name=first_name.strip(),
        last_name=(last_name or "").strip(),
        phone=phone.strip(),
        national_id=normalize_national_id(national_id),
        gender=gender,
        date_of_birth=date_of_birth,
        address=address.strip() or None,
        notes=notes.strip() or None,
        **medical
    )

    db.add(patient)

    # Flush sends the INSERT to the database so patient.id is available
    db.flush()

    patient.patient_code = f"P{patient.id:06d}"

    log_action(
        db, "PATIENT_CREATED", "patient", patient.id,
        patient.patient_code
    )

    db.commit()

    db.refresh(patient)

    return patient


# ----------------------------------------------------
# Update
# ----------------------------------------------------

@requires("patients.edit")
@db_write
def update_patient(
        db,
        patient,
        first_name,
        last_name,
        phone,
        national_id,
        gender,
        date_of_birth,
        address,
        notes,
        medical=None
):

    validate_patient(
        db,
        first_name,
        last_name,
        phone,
        national_id,
        patient.id
    )

    medical = clean_medical(medical)

    patient.first_name = first_name.strip()
    patient.last_name = (last_name or "").strip()
    patient.phone = phone.strip()

    patient.national_id = normalize_national_id(national_id)

    patient.gender = gender

    patient.date_of_birth = date_of_birth

    patient.address = (
        address.strip()
        if address
        else None
    )

    patient.notes = (
        notes.strip()
        if notes
        else None
    )

    for name, value in medical.items():
        setattr(patient, name, value)

    log_action(
        db, "PATIENT_UPDATED", "patient", patient.id,
        patient.patient_code
    )

    db.commit()
    db.refresh(patient)

    return patient


# ----------------------------------------------------
# Delete
# ----------------------------------------------------

def _plural(count, word):

    return f"{count} {word}" + ("" if count == 1 else "s")


@requires("patients.delete")
def get_delete_blockers(db, patient_id):

    """
    What stops a patient from being deleted:
    {"visits": n, "appointments": n, "invoices": n}  (zeros left out).
    Medical and financial records are never deleted with a patient.
    """

    counts = {
        "visits": db.query(Visit).filter(
            Visit.patient_id == patient_id).count(),
        "appointments": db.query(Appointment).filter(
            Appointment.patient_id == patient_id).count(),
        "invoices": db.query(Billing).filter(
            Billing.patient_id == patient_id).count(),
    }

    return {name: n for name, n in counts.items() if n}


@requires("patients.delete")
@db_write
def delete_patient(db, patient_id):

    """
    Delete a patient who has no visits, appointments or invoices.
    """

    patient = (
        db.query(Patient).filter(Patient.id == patient_id).first()
    )

    if not patient:
        raise ValueError("The patient no longer exists.")

    blockers = get_delete_blockers(db, patient_id)

    if blockers:

        raise ValueError(
            f"{patient.first_name} {patient.last_name or ''} "
            f"({patient.patient_code}) cannot be deleted because the "
            f"patient has "
            + ", ".join(
                _plural(n, name[:-1]) for name, n in blockers.items()
            )
            + ". These records must be kept."
        )

    code = patient.patient_code
    name = f"{patient.first_name} {patient.last_name or ''}".strip()

    db.delete(patient)

    log_action(
        db, "PATIENT_DELETED", "patient", patient_id, f"{code} {name}"
    )

    db.commit()