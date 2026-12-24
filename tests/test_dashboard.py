from datetime import date, timedelta

from backend.services.dashboard_service import (
    get_dashboard_details,
    get_dashboard_statistics,
)
from backend.services.patient_service import create_patient
from backend.services.visit_service import create_visit


def test_administrator_sees_every_section(db, login_as):
    login_as("Administrator")

    stats = get_dashboard_statistics(db)
    details = get_dashboard_details(db)

    for key in ("patients", "new_patients", "appointments",
                "collected_today", "unpaid", "low_stock"):
        assert key in stats

    for key in ("appointments", "follow_ups", "unpaid", "low_stock",
                "expiring"):
        assert key in details


def test_each_role_gets_only_its_sections(db, login_as):
    login_as("Receptionist")
    details = get_dashboard_details(db)
    assert "appointments" in details and "unpaid" not in details
    assert "low_stock" not in details
    assert "follow_ups" not in details        # needs visits.view

    login_as("Accountant")
    details = get_dashboard_details(db)
    assert "unpaid" in details and "appointments" not in details

    login_as("Inventory Manager")
    details = get_dashboard_details(db)
    assert "low_stock" in details and "unpaid" not in details


def test_follow_up_shows_in_the_list(db, login_as):
    login_as("Administrator")

    patient = create_patient(
        db, first_name="Sara", last_name="Ali", phone="0100000000",
        national_id="29001011234567", gender="", date_of_birth=None,
        address="", notes="")

    create_visit(db, patient.id, complaint="x", diagnosis="Dry eye",
                 follow_up_date=date.today() + timedelta(days=3))

    follow_ups = get_dashboard_details(db)["follow_ups"]

    assert follow_ups[0]["patient"] == "Sara Ali"
    assert follow_ups[0]["diagnosis"] == "Dry eye"
