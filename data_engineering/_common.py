"""Small helpers shared by the data-engineering tools."""

import os

from sqlalchemy import create_engine


def get_engine(url=None):
    """
    Engine for the tools.

    Order: explicit ``url`` -> DE_DATABASE_URL -> the program's own engine
    (the DB_* settings in .env). The program's engine is imported late, so
    importing this package never needs a database.
    """

    url = url or os.environ.get("DE_DATABASE_URL")

    if url:
        return create_engine(url, pool_pre_ping=True)

    from backend.database.db import engine

    return engine


def load_models():
    """Import every model so that Base.metadata knows all the tables."""

    import backend.models  # noqa: F401  (the package registers all tables)

    from backend.database.db import Base

    return Base.metadata


def money(value):
    return round(float(value or 0), 2)


def age_band(age):
    """Age groups used by the warehouse and the reports."""

    if age is None:
        return "unknown"

    if age < 0:
        return "unknown"

    if age < 18:
        return "0-17"

    if age < 40:
        return "18-39"

    if age < 60:
        return "40-59"

    return "60+"


def status_for(total, paid):
    """Same rule the program uses for the invoice status."""

    total, paid = money(total), money(paid)

    if total > 0 and paid >= total:
        return "Paid"

    if paid > 0:
        return "Partial"

    return "Unpaid"
