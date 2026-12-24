"""
Create all tables that do not exist yet.

Run from the project root:

    python -m backend.database.create_tables

Note: this never changes tables that already exist. After a model change
on a database with test data, use backend/database/reset_db.py instead.
"""
from backend.models.prescription_item import PrescriptionItem
from backend.models.clinic_info import ClinicInfo
from backend.database.db import Base, engine
from backend.models.service_price import ServicePrice
# Importing the package registers every model with Base.metadata
import backend.models  # noqa: F401


def main():
    print("Creating tables...")

    Base.metadata.create_all(bind=engine)

    print("Done!")


if __name__ == "__main__":
    main()
