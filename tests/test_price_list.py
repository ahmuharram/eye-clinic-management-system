import pytest

from backend.services.service_price_service import (
    create_service_price,
    get_service_prices,
    update_service_price,
)


def test_add_and_list_prices(db, login_as):
    login_as("Administrator")

    create_service_price(db, "Consultation - Dr A", "Consultation", "50")
    create_service_price(db, "Consultation - Dr B", "Consultation", "800,5")
    create_service_price(db, "OCT scan", "", 300)

    rows = get_service_prices(db)

    assert [r.name for r in rows] == [
        "Consultation - Dr A", "Consultation - Dr B", "OCT scan"]
    assert float(rows[1].price) == 800.5
    assert rows[2].category == "General"


def test_bad_prices_and_duplicates_are_refused(db, login_as):
    login_as("Administrator")

    create_service_price(db, "Scan", "X", 10)

    for bad in ("abc", "-5", "", "nan", "1e99"):
        with pytest.raises(ValueError):
            create_service_price(db, "Other", "X", bad)

    with pytest.raises(ValueError):
        create_service_price(db, "scan", "X", 10)      # same name

    with pytest.raises(ValueError):
        create_service_price(db, "  ", "X", 10)


def test_hidden_services_leave_the_invoice_list(db, login_as):
    login_as("Administrator")

    row = create_service_price(db, "Old service", "X", 10)
    update_service_price(db, row.id, "Old service", "X", 12, is_active=False)

    assert get_service_prices(db) == []
    assert len(get_service_prices(db, include_inactive=True)) == 1


def test_who_may_edit_the_prices(db, login_as):
    login_as("Receptionist")

    with pytest.raises(PermissionError):
        create_service_price(db, "Scan", "X", 10)

    # but the receptionist can read them to make invoices
    assert get_service_prices(db) == []

    login_as("Doctor")

    with pytest.raises(PermissionError):
        get_service_prices(db)
