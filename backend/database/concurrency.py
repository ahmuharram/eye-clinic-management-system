"""
Helpers that keep two people from clashing when they use the program
at the same time (on different computers).
"""

from sqlalchemy import text


def lock(db, name):

    """
    Wait for our turn on `name`, until this transaction ends (commit or
    rollback). Everyone who locks the same name is served one at a time.

    Use it before "look for a free number / free time, then save", so two
    people cannot both find the same number or the same time free:

        lock(db, "invoice_number")
        number = next_number(db)
        ... save ... db.commit()

    Does nothing on databases without advisory locks (the SQLite used by
    the tests).
    """

    if db.get_bind().dialect.name != "postgresql":
        return

    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:name))"),
        {"name": name}
    )
