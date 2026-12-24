"""
Patient files: ID cards, X-rays, lab results, photos, PDFs.

Photos are shrunk before they are saved (a phone photo is often 5 MB; the
doctor only needs it readable), so the database stays small. Files are
kept in the database so every computer can open them.
"""

import io
import os

from backend.database.transaction import db_write
from backend.models.patient import Patient
from backend.models.patient_file import PatientFile
from backend.security.authorization import require_permission, requires
from backend.security.session import get_current_user
from backend.services.audit_service import log_action

KINDS = ("ID card", "X-ray", "Lab results", "Photos", "Surgery", "Other")

EYES = ("R", "L", "B")

IMAGE_TYPES = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
    "gif": "image/gif", "bmp": "image/bmp", "webp": "image/webp",
}

ALLOWED = dict(IMAGE_TYPES, pdf="application/pdf")

MAX_UPLOAD = 25 * 1024 * 1024     # what a person may pick
MAX_PDF = 10 * 1024 * 1024        # PDFs are stored as they are
MAX_SIDE = 1800                   # longest side of a stored photo, pixels
TARGET_BYTES = 1_200_000

MAX_FILES_PER_PATIENT = 200


def _extension(filename):

    return os.path.splitext(filename or "")[1].lstrip(".").lower()


def shrink_image(raw):

    """Returns (jpeg or png bytes, mime). Raises if it is not a picture."""

    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError,
            Image.DecompressionBombError):
        raise Exception("This file is not a readable picture.")

    image = ImageOps.exif_transpose(image)

    has_alpha = image.mode in ("RGBA", "LA") or (
        image.mode == "P" and "transparency" in image.info)

    side = MAX_SIDE
    quality = 80

    while True:

        work = image.copy()
        work.thumbnail((side, side))

        out = io.BytesIO()

        if has_alpha:
            work.save(out, "PNG", optimize=True)
            mime = "image/png"
        else:
            work.convert("RGB").save(out, "JPEG", quality=quality)
            mime = "image/jpeg"

        data = out.getvalue()

        if len(data) <= TARGET_BYTES or side < 500:
            return data, mime

        if quality > 55 and not has_alpha:
            quality -= 10
        else:
            side = int(side * 0.8)
            quality = 70


@requires("files.upload")
@db_write
def add_file(db, patient_id, filename, raw, kind, eye=None, note=""):

    patient = db.get(Patient, patient_id)

    if not patient:
        raise Exception("Patient not found.")

    # cut any folder part, whichever slash was used
    filename = (filename or "").replace("\\", "/").split("/")[-1].strip()

    extension = _extension(filename)

    if extension not in ALLOWED:
        raise Exception(
            f"{filename or 'This file'}: only pictures and PDF files are "
            "allowed."
        )

    if not raw:
        raise Exception(f"{filename} is empty.")

    if len(raw) > MAX_UPLOAD:
        raise Exception(f"{filename} is too big (25 MB at most).")

    if kind not in KINDS:
        kind = "Other"

    if eye not in EYES:
        eye = None

    if extension == "pdf":

        if not raw.startswith(b"%PDF"):
            raise Exception(f"{filename} is not a real PDF file.")

        if len(raw) > MAX_PDF:
            raise Exception(f"{filename} is too big (10 MB at most for PDF).")

        data, mime = raw, "application/pdf"

    else:

        data, mime = shrink_image(raw)

        if mime == "image/jpeg" and extension != "jpg":
            filename = os.path.splitext(filename)[0] + ".jpg"
        elif mime == "image/png" and extension != "png":
            filename = os.path.splitext(filename)[0] + ".png"

    count = db.query(PatientFile).filter(
        PatientFile.patient_id == patient_id).count()

    if count >= MAX_FILES_PER_PATIENT:
        raise Exception("This patient already has too many files.")

    record = PatientFile(
        patient_id=patient_id, kind=kind, eye=eye, filename=filename[:200],
        mime=mime, size=len(data), note=(note or "").strip()[:200] or None,
        uploaded_by=getattr(get_current_user(), "username", None),
        data=data,
    )

    db.add(record)
    db.flush()

    log_action(
        db, "FILE_ADDED", "patient", patient_id,
        f"{patient.patient_code}: {kind} {filename}"
    )

    db.commit()
    db.refresh(record)

    return record


def list_files(db, patient_id):

    """File details, without the content."""

    require_permission("files.view")

    return [
        {
            "id": f.id, "kind": f.kind, "eye": f.eye or "",
            "filename": f.filename, "mime": f.mime, "size": f.size,
            "note": f.note or "", "uploaded_by": f.uploaded_by or "",
            "uploaded_at": f.uploaded_at,
        }
        for f in db.query(PatientFile)
        .filter(PatientFile.patient_id == patient_id)
        .order_by(PatientFile.id.desc()).all()
    ]


def count_files(db, patient_id):

    require_permission("files.view")

    return db.query(PatientFile).filter(
        PatientFile.patient_id == patient_id).count()


def get_file(db, file_id):

    """(filename, mime, bytes) of one file."""

    require_permission("files.view")

    record = db.get(PatientFile, file_id)

    if not record:
        raise Exception("This file no longer exists.")

    return record.filename, record.mime, bytes(record.data)


@requires("files.delete")
@db_write
def delete_file(db, file_id):

    record = db.get(PatientFile, file_id)

    if not record:
        raise Exception("This file no longer exists.")

    log_action(
        db, "FILE_DELETED", "patient", record.patient_id,
        f"{record.kind} {record.filename}"
    )

    db.delete(record)
    db.commit()
