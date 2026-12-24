import functools
import logging

logger = logging.getLogger(__name__)


def db_write(func):
    """
    Decorator for service functions that change the database.

    The first argument (or the keyword `db`) must be the SQLAlchemy session.
    If anything fails, the session is rolled back so it stays usable
    instead of being stuck in a failed transaction, and the original
    error is raised again.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):

        db = kwargs.get("db", args[0] if args else None)

        try:
            return func(*args, **kwargs)

        except Exception:

            if db is not None:
                db.rollback()

            raise

    return wrapper
