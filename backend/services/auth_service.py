from datetime import datetime, timedelta, timezone

from sqlalchemy import func

from backend.models.user import User
from backend.security.passwords import verify_password
from backend.security.session import set_current_user, clear_current_user
from backend.services.audit_service import log_action

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


class AuthenticationError(Exception):
    """Login refused for a reason the user should be told about."""


def _as_utc(value):
    # SQLite returns naive datetimes, PostgreSQL returns aware ones
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value


def authenticate_user(
        db,
        username,
        password
):
    """
    Return the User on success, None on wrong username/password.

    Raises AuthenticationError if the account is disabled or temporarily
    locked after too many failed attempts. On success the logged-in user
    is stored in the security session (used by role checks and the audit
    log).
    """

    # Usernames are unique ignoring capital letters (see user_service),
    # so the login ignores them too, and stray spaces are dropped.
    username = (username or "").strip()

    user = (
        db.query(User)
        .filter(func.lower(User.username) == username.lower())
        .first()
    )

    if not user:
        log_action(
            db, "LOGIN_FAILED", "user",
            details="unknown username",
            username=username[:50]
        )
        db.commit()
        return None

    now = datetime.now(timezone.utc)
    locked_until = _as_utc(user.locked_until)

    if locked_until and locked_until > now:

        minutes = int((locked_until - now).total_seconds() // 60) + 1

        raise AuthenticationError(
            "Too many failed attempts. "
            f"Try again in about {minutes} minute(s)."
        )

    if not verify_password(password or "", user.password_hash):

        user.failed_attempts = (user.failed_attempts or 0) + 1

        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
            user.failed_attempts = 0
            log_action(
                db, "ACCOUNT_LOCKED", "user", user.id,
                f"{LOCKOUT_MINUTES} minute lockout",
                username=user.username, user_id=user.id
            )

        log_action(
            db, "LOGIN_FAILED", "user", user.id,
            username=user.username, user_id=user.id
        )

        db.commit()
        return None

    # Password is correct; only now reveal that the account is disabled
    if not user.active:

        log_action(
            db, "LOGIN_BLOCKED", "user", user.id,
            "account disabled",
            username=user.username, user_id=user.id
        )
        db.commit()

        raise AuthenticationError(
            "This account is disabled. Contact an administrator."
        )

    user.failed_attempts = 0
    user.locked_until = None

    log_action(
        db, "LOGIN", "user", user.id,
        username=user.username, user_id=user.id
    )

    db.commit()

    # commit expires the object; reload it so it stays usable after the
    # database session is closed
    db.refresh(user)

    set_current_user(user)

    return user


def logout_user(db=None):

    from backend.security.session import get_current_user

    user = get_current_user()

    if user is not None and db is not None:
        log_action(db, "LOGOUT", "user", user.id)
        db.commit()

    clear_current_user()