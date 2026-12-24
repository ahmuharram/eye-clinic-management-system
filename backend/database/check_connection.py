"""
Check that the database settings in backend/.env work.

Run from the project root:

    python -m backend.database.check_connection
"""

from sqlalchemy import text

from backend.database.db import engine


def main():

    try:
        with engine.connect() as connection:
            result = connection.execute(text("SELECT version();"))

            for row in result:
                print(row[0])

        print("\nDatabase connection successful!")

    except Exception as error:
        print(f"\nConnection failed:\n{error}")


if __name__ == "__main__":
    main()
