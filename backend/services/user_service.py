from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database.transaction import db_write
from backend.models.user import User

from backend.security.passwords import (
    hash_password,
    verify_password,
    validate_password_strength
)

from backend.security.authorization import (
    require_role
)

from backend.security.session import get_current_user
from backend.services.audit_service import log_action
from backend.utils.permissions import ROLE_PERMISSIONS

VALID_ROLES = tuple(ROLE_PERMISSIONS.keys())


def get_all_users(db):

    return (
        db.query(User)
        .order_by(User.username)
        .all()
    )


def get_user_by_id(
        db,
        user_id
):

    return (
        db.query(User)
        .filter(User.id == user_id)
        .first()
    )


def get_user_by_username(
        db,
        username
):

    return (
        db.query(User)
        .filter(User.username == username)
        .first()
    )


def _username_taken(db, username, excluding_user_id=None):
    """True if another account already uses this name (ignoring case)."""

    query = db.query(User).filter(
        func.lower(User.username) == username.lower()
    )

    if excluding_user_id is not None:
        query = query.filter(User.id != excluding_user_id)

    return query.first() is not None


def _validate_role(role):

    if role not in VALID_ROLES:
        raise ValueError(
            "Invalid role. Choose one of: " + ", ".join(VALID_ROLES)
        )


def _count_active_admins(db, excluding_user_id=None):

    query = (
        db.query(User)
        .filter(
            User.role == "Administrator",
            User.active.is_(True)
        )
    )

    if excluding_user_id is not None:
        query = query.filter(User.id != excluding_user_id)

    return query.count()


@db_write
def create_user(
        db: Session,
        current_user,
        username: str,
        password: str,
        role: str
):

    # Bootstrap: while no users exist at all, the first account may be
    # created without being logged in, but it must be an Administrator.
    is_bootstrap = (
        current_user is None
        and db.query(User).count() == 0
    )

    if is_bootstrap:

        if role != "Administrator":
            raise ValueError(
                "The first user must be an Administrator."
            )

    else:

        require_role(
            current_user,
            ["Administrator"]
        )

    username = (username or "").strip()

    if not username:
        raise ValueError("Username is required.")

    _validate_role(role)
    validate_password_strength(password)

    if _username_taken(db, username):

        raise ValueError(
            "Username already exists."
        )

    user = User(
        username=username,
        password_hash=hash_password(
            password
        ),
        role=role,
        active=True
    )

    db.add(user)

    db.flush()

    log_action(
        db, "USER_CREATED", "user", user.id,
        f"username={username} role={role}",
        username=getattr(current_user, "username", "bootstrap"),
        user_id=getattr(current_user, "id", None)
    )

    db.commit()

    db.refresh(user)

    return user


@db_write
def update_user(
        db,
        current_user,
        user_id,
        username,
        role,
        active
):

    require_role(
        current_user,
        ["Administrator"]
    )

    user = get_user_by_id(
        db,
        user_id
    )

    if not user:

        raise Exception(
            "User not found."
        )

    username = (username or "").strip()

    if not username:
        raise ValueError("Username is required.")

    _validate_role(role)

    if _username_taken(db, username, excluding_user_id=user.id):
        raise ValueError("Username already exists.")

    if current_user.id == user.id and not active:
        raise ValueError(
            "You cannot deactivate your own account."
        )

    # Never leave the system without an active administrator
    was_active_admin = user.role == "Administrator" and user.active
    stays_active_admin = role == "Administrator" and bool(active)

    if was_active_admin and not stays_active_admin:

        if _count_active_admins(db, excluding_user_id=user.id) == 0:
            raise ValueError(
                "There must be at least one active Administrator."
            )

    changes = []

    if user.username != username:
        changes.append(f"username {user.username}->{username}")

    if user.role != role:
        changes.append(f"role {user.role}->{role}")

    if bool(user.active) != bool(active):
        changes.append(f"active {user.active}->{bool(active)}")

    user.username = username
    user.role = role
    user.active = active

    if active:
        # Re-enabling an account also clears any lockout
        user.failed_attempts = 0
        user.locked_until = None

    log_action(
        db, "USER_UPDATED", "user", user.id,
        "; ".join(changes) or "no changes"
    )

    db.commit()

    db.refresh(user)

    return user


@db_write
def reset_password(
        db,
        current_user,
        user_id,
        new_password
):

    require_role(
        current_user,
        ["Administrator"]
    )

    validate_password_strength(new_password)

    user = get_user_by_id(
        db,
        user_id
    )

    if not user:

        raise Exception(
            "User not found."
        )

    user.password_hash = hash_password(
        new_password
    )

    # An administrator reset also unlocks the account
    user.failed_attempts = 0
    user.locked_until = None

    log_action(
        db, "PASSWORD_RESET", "user", user.id,
        f"username={user.username}"
    )

    db.commit()

    db.refresh(user)

    return user


@db_write
def delete_user(
        db,
        current_user,
        user_id
):

    require_role(
        current_user,
        ["Administrator"]
    )

    if current_user.id == user_id:

        raise Exception(
            "You cannot delete your own account."
        )

    user = get_user_by_id(
        db,
        user_id
    )

    if not user:

        raise Exception(
            "User not found."
        )

    if user.role == "Administrator" and user.active:

        if _count_active_admins(db, excluding_user_id=user.id) == 0:
            raise ValueError(
                "There must be at least one active Administrator."
            )

    log_action(
        db, "USER_DELETED", "user", user.id,
        f"username={user.username} role={user.role}"
    )

    db.delete(user)

    db.commit()


@db_write
def change_password(
        db,
        user_id,
        current_password,
        new_password
):

    # People may only change their OWN password here; an administrator
    # who needs to change someone else's uses reset_password().
    signed_in = get_current_user()

    if signed_in is None or signed_in.id != user_id:

        raise PermissionError(
            "You can only change your own password."
        )

    user = get_user_by_id(
        db,
        user_id
    )

    if not user:

        raise Exception(
            "User not found."
        )

    if not verify_password(
            current_password,
            user.password_hash):

        raise Exception(
            "Current password is incorrect."
        )

    validate_password_strength(new_password)

    if verify_password(new_password, user.password_hash):

        raise ValueError(
            "The new password must be different from the current one."
        )

    user.password_hash = hash_password(
        new_password
    )

    log_action(
        db, "PASSWORD_CHANGED", "user", user.id,
        username=user.username, user_id=user.id
    )

    db.commit()

    db.refresh(user)

    return user