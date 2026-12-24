from backend.database.transaction import db_write
from backend.security.authorization import requires
from backend.services.audit_service import log_action

from backend.models.clinic_settings import ClinicSettings


def get_settings(db):

    settings = db.query(
        ClinicSettings
    ).first()

    if not settings:

        settings = ClinicSettings()

        db.add(settings)
        db.commit()
        db.refresh(settings)

    return settings


@requires("settings")
@db_write
def save_settings(
        db,
        clinic_name,
        address,
        phone,
        email,
        currency,
        vat_percentage,
        invoice_footer
):

    settings = get_settings(db)

    settings.clinic_name = clinic_name
    settings.address = address
    settings.phone = phone
    settings.email = email
    settings.currency = currency
    settings.vat_percentage = vat_percentage
    settings.invoice_footer = invoice_footer

    log_action(
        db, "SETTINGS_UPDATED", "clinic_settings", settings.id
    )

    db.commit()

    db.refresh(settings)

    return settings