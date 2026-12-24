"""
Create the first Administrator account.

Run from the project root:

    python -m backend.create_admin

This only works while the users table is empty. After that, administrators
create other accounts from the Users page in the application.
"""

import getpass

from backend.database.db import SessionLocal
from backend.services.user_service import create_user


def main():

    username = input("Admin username [admin]: ").strip() or "admin"

    print("Password rules: at least 8 characters, with a letter and a number.")

    password = getpass.getpass("Admin password: ")
    confirm = getpass.getpass("Repeat password: ")

    if password != confirm:
        print("Passwords do not match.")
        return

    print("Creating administrator...")

    db = SessionLocal()

    try:
        user = create_user(
            db=db,
            current_user=None,
            username=username,
            password=password,
            role="Administrator"
        )

        print(f"Administrator created: {user.username}")

    except Exception as error:
        print(f"Could not create administrator: {error}")

    finally:
        db.close()


if __name__ == "__main__":
    main()