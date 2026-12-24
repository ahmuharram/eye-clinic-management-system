"""
DELETE ALL DATA and recreate every table.

Only for development / test data. Run from the project root:

    python -m backend.database.reset_db

Use this once after updating to this version, because new columns
(users.failed_attempts, users.locked_until) and the new audit_log table
are not added to existing tables by create_all.
"""

from backend.database.db import Base, engine

import backend.models  # noqa: F401


def main():
    print(f"Database: {engine.url.render_as_string(hide_password=True)}")
    print("This will DELETE ALL DATA in this database.")

    if input('Type "RESET" to continue: ').strip() != "RESET":
        print("Cancelled.")
        return

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    print("Done. Now create the first administrator:")
    print("    python -m backend.create_admin")


if __name__ == "__main__":
    main()
