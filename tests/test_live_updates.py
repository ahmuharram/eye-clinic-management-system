import pytest

from backend.database import live_updates
from backend.database.concurrency import lock
from backend.services.patient_service import create_patient


@pytest.fixture()
def sent():
    """Records the notifications instead of sending them to PostgreSQL."""

    messages = []

    live_updates.install(
        notify=lambda session, tables: messages.append(set(tables))
    )

    yield messages

    live_updates.uninstall()


def test_saving_a_patient_reports_the_changed_tables(db, login_as, sent):
    login_as("Receptionist")

    create_patient(
        db, first_name="Sara", last_name="Ali", phone="0100000000",
        national_id="12345678901234", gender="", date_of_birth=None,
        address="", notes=""
    )

    tables = set().union(*sent)

    assert "patients" in tables


def test_a_failing_notification_never_breaks_a_save(db, login_as):
    def broken(session, tables):
        raise RuntimeError("network down")

    live_updates.install(notify=broken)

    try:
        login_as("Receptionist")

        patient = create_patient(
            db, first_name="Sara", last_name="Ali", phone="0100000000",
            national_id="12345678901234", gender="", date_of_birth=None,
            address="", notes=""
        )

        assert patient.id is not None

    finally:
        live_updates.uninstall()


def test_lock_does_nothing_on_sqlite(db):
    lock(db, "anything")      # must not raise
