from sqlalchemy import or_

from backend.database.transaction import db_write
from backend.security.authorization import requires, require_permission
from backend.database.concurrency import lock
from backend.services.audit_service import log_action

from backend.models.doctor import Doctor


def generate_doctor_code(db):

    # two computers adding a doctor at once take turns
    lock(db, "doctor_code")

    codes = db.query(Doctor.doctor_code).all()

    numbers = []

    for (code,) in codes:

        digits = "".join(
            ch for ch in code if ch.isdigit()
        )

        if digits:
            numbers.append(int(digits))

    next_number = (max(numbers) if numbers else 0) + 1

    return f"DOC-{next_number:04d}"


@requires("doctors.create")
@db_write
def create_doctor(
        db,
        first_name,
        last_name,
        specialty,
        phone,
        email
):

    first_name = first_name.strip()
    last_name = last_name.strip()
    specialty = specialty.strip()
    phone = phone.strip()
    email = email.strip()

    if not first_name:
        raise Exception("First name is required.")

    if not last_name:
        raise Exception("Last name is required.")

    doctor_code = generate_doctor_code(db)

    doctor = Doctor(
        doctor_code=doctor_code,
        first_name=first_name,
        last_name=last_name,
        specialty=specialty,
        phone=phone,
        email=email
    )

    db.add(doctor)

    db.flush()

    log_action(
        db, "DOCTOR_CREATED", "doctor", doctor.id,
        doctor.doctor_code
    )

    db.commit()

    db.refresh(doctor)

    return doctor


def get_all_doctors(db):

    return (
        db.query(Doctor)
        .order_by(
            Doctor.last_name
        )
        .all()
    )


def get_doctor_by_code(
        db,
        doctor_code
):

    return (
        db.query(Doctor)
        .filter(
            Doctor.doctor_code == doctor_code
        )
        .first()
    )


def get_doctor_by_id(db, doctor_id):

    return (
        db.query(Doctor)
        .filter(
            Doctor.id == doctor_id
        )
        .first()
    )


def get_active_doctors(db):

    return (
        db.query(Doctor)
        .filter(
            Doctor.active == True
        )
        .order_by(
            Doctor.last_name
        )
        .all()
    )


@requires("doctors.edit")
@db_write
def update_doctor(
        db,
        doctor,
        first_name,
        last_name,
        specialty,
        phone,
        email,
        active=None
):

    # Changing active / inactive needs its own permission
    if active is not None and active != doctor.active:
        require_permission("doctors.deactivate")

    doctor.first_name = first_name.strip()
    doctor.last_name = last_name.strip()
    doctor.specialty = specialty.strip()
    doctor.phone = phone.strip()
    doctor.email = email.strip()

    if active is not None:
        doctor.active = active

    log_action(
        db, "DOCTOR_UPDATED", "doctor", doctor.id,
        doctor.doctor_code
    )

    db.commit()

    db.refresh(doctor)

    return doctor


def search_doctors(
        db,
        search_text
):

    search = f"%{search_text}%"

    return (
        db.query(Doctor)
        .filter(
            or_(
                Doctor.doctor_code.ilike(search),
                Doctor.first_name.ilike(search),
                Doctor.last_name.ilike(search),
                Doctor.specialty.ilike(search),
                Doctor.phone.ilike(search),
                Doctor.email.ilike(search)
            )
        )
        .order_by(
            Doctor.last_name,
            Doctor.first_name
        )
        .all()
    )
