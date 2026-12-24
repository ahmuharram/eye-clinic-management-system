"""
Archived patients: hidden from the normal patients list, nothing deleted.
Their visits, invoices and decisions stay exactly as they are, and the
patient can be restored at any time.
"""

from backend.database.transaction import db_write
from backend.models.batch16 import PatientArchive
from backend.models.patient import Patient
from backend.security.authorization import require_permission, requires
from backend.security.session import get_current_user
from backend.services.audit_service import log_action


def archived_ids(db):

    return {row[0] for row in db.query(PatientArchive.patient_id)}


def is_archived(db, patient_id):

    return db.get(PatientArchive, patient_id) is not None


@requires("patients.archive")
@db_write
def archive_patient(db, patient_id, reason=""):

    patient = db.get(Patient, patient_id)

    if not patient:
        raise Exception("This patient no longer exists.")

    if db.get(PatientArchive, patient_id):
        return False

    db.add(PatientArchive(
        patient_id=patient_id, reason=(reason or "").strip() or None,
        archived_by=get_current_user().username))

    log_action(db, "PATIENT_ARCHIVED", "patient", patient_id,
               f"{patient.patient_code}: {(reason or '').strip() or '-'}")

    db.commit()

    return True


@requires("patients.archive")
@db_write
def restore_patient(db, patient_id):

    row = db.get(PatientArchive, patient_id)

    if not row:
        return False

    patient = db.get(Patient, patient_id)

    db.delete(row)

    log_action(db, "PATIENT_RESTORED", "patient", patient_id,
               patient.patient_code if patient else "")

    db.commit()

    return True


def archive_info(db):

    """{patient_id: (reason, by, when)} of every archived patient."""

    require_permission("patients")

    return {
        row.patient_id: (row.reason or "", row.archived_by or "",
                         row.archived_at)
        for row in db.query(PatientArchive)
    }
