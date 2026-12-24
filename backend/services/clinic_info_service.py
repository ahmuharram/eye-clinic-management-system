import logging

from backend.database.transaction import db_write
from backend.models.clinic_info import ClinicInfo
from backend.security.authorization import requires
from backend.services.audit_service import log_action

logger = logging.getLogger(__name__)

# Used until the clinic changes them in Settings. The phone number and
# e-mail are empty on purpose: they are printed only if the clinic enters
# them.
DEFAULTS = {
    "name_ar": "عيادة العيون",
    "name_en": "Demo Eye Clinic",
    "address_ar": "المدينة، البلد",
    "address_en": "City, Country",
    "phone": "",
    "footer": "",
}

LABELS = {
    "name_ar": "Clinic name (Arabic)",
    "name_en": "Clinic name (English)",
    "address_ar": "Address (Arabic)",
    "address_en": "Address (English)",
    "phone": "Phone (printed only if filled in)",
    "footer": "Note at the bottom of documents",
}


def get_clinic_info(db):

    """The clinic details, with defaults for anything not yet saved."""

    info = dict(DEFAULTS)

    try:
        for row in db.query(ClinicInfo).all():
            if row.key in info and row.value is not None:
                info[row.key] = row.value

    except Exception:
        # the table may not exist yet: documents still print
        db.rollback()
        logger.warning("Could not read clinic_info", exc_info=True)

    return info


@requires("settings.clinic")
@db_write
def save_clinic_info(db, values):

    for key in DEFAULTS:

        if key not in values:
            continue

        value = (values[key] or "").strip()

        row = db.query(ClinicInfo).filter(ClinicInfo.key == key).first()

        if row:
            row.value = value
        else:
            db.add(ClinicInfo(key=key, value=value))

    log_action(db, "CLINIC_INFO_UPDATED", "clinic_info", 0, None)

    db.commit()
