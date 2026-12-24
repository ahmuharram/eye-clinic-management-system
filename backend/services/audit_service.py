import logging
from datetime import datetime, timedelta

from sqlalchemy import or_

from backend.models.audit_log import AuditLog
from backend.security.authorization import requires
from backend.security.session import get_current_user

logger = logging.getLogger(__name__)

PAGE_SIZE = 200


def log_action(
        db,
        action,
        entity=None,
        entity_id=None,
        details=None,
        username=None,
        user_id=None
):

    """
    Add an audit entry to the current transaction.

    The entry is NOT committed here: it is saved (or rolled back) together
    with the change it describes. `details` must never contain passwords or
    other secrets.
    """

    if username is None or user_id is None:

        current = get_current_user()

        if current:
            username = username or getattr(current, "username", None)
            user_id = (
                user_id if user_id is not None
                else getattr(current, "id", None)
            )

    db.add(
        AuditLog(
            user_id=user_id,
            username=username,
            action=action,
            entity=entity,
            entity_id=entity_id,
            details=details,
        )
    )


def get_recent_audit_entries(db, limit=200):

    return (
        db.query(AuditLog)
        .order_by(AuditLog.id.desc())
        .limit(limit)
        .all()
    )


# ---------------------------------------------------------------
# The audit screen
# ---------------------------------------------------------------

def _day_range(preset, now=None):

    """(start, end) for "today", "7", "30"; None for all time."""

    now = now or datetime.now().astimezone()

    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)

    if preset == "today":
        return midnight, None

    if preset in ("7", "30"):
        return midnight - timedelta(days=int(preset) - 1), None

    return None, None


@requires("audit")
def get_audit_entries(
        db,
        username=None,
        action=None,
        period=None,
        text=None,
        limit=PAGE_SIZE,
        offset=0
):

    """
    One page of audit entries, newest first.

    Returns (entries, has_more).
    """

    query = db.query(AuditLog)

    if username:
        query = query.filter(AuditLog.username == username)

    if action:
        query = query.filter(AuditLog.action == action)

    start, end = _day_range(period)

    if start is not None:
        query = query.filter(AuditLog.created_at >= start)

    if end is not None:
        query = query.filter(AuditLog.created_at < end)

    text = (text or "").strip()

    if text:

        like = f"%{text}%"

        query = query.filter(
            or_(
                AuditLog.details.ilike(like),
                AuditLog.entity.ilike(like),
                AuditLog.username.ilike(like),
                AuditLog.action.ilike(like),
            )
        )

    rows = (
        query.order_by(AuditLog.id.desc())
        .offset(offset)
        .limit(limit + 1)
        .all()
    )

    return rows[:limit], len(rows) > limit


@requires("audit")
def get_audit_filter_values(db):

    """The users and actions that appear in the log, for the filter boxes."""

    users = [
        name for (name,) in
        db.query(AuditLog.username).distinct().order_by(AuditLog.username)
        if name
    ]

    actions = [
        name for (name,) in
        db.query(AuditLog.action).distinct().order_by(AuditLog.action)
        if name
    ]

    return users, actions
