"""
Run this on any computer to check that it can use the clinic database:

    python scripts/check_connection.py

It prints OK or says what is wrong. It never prints the password.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import text  # noqa: E402


def main():

    try:
        from backend.database.db import engine
    except Exception as error:
        print(f"SETTINGS PROBLEM: {error}")
        return 1

    url = engine.url

    print(f"Server: {url.host}:{url.port}   Database: {url.database}   "
          f"User: {url.username}")

    try:
        started = time.time()

        with engine.connect() as connection:

            version = connection.execute(text("SHOW server_version")).scalar()

            patients = connection.execute(
                text("SELECT count(*) FROM patients")
            ).scalar()

        print(f"OK - PostgreSQL {version}, {patients} patients, "
              f"answered in {(time.time() - started) * 1000:.0f} ms")

        return 0

    except Exception as error:

        message = str(error).splitlines()[0] if str(error) else repr(error)

        print(f"CANNOT CONNECT: {message}")
        print()
        print("Check: the server computer is on; DB_HOST is its address; "
              "the firewall allows port 5432; pg_hba.conf allows this "
              "computer; the user and password are right.")

        return 1


if __name__ == "__main__":
    sys.exit(main())
