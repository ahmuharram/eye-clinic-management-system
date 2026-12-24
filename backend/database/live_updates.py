"""
Tells the other computers that something changed.

Whenever a session changes data, the names of the tables that changed are
sent with PostgreSQL's NOTIFY, inside the same transaction. PostgreSQL
delivers the message only if the transaction is committed (a rolled-back
save tells nobody), and it uses the connection the save already has.
Every running copy of the program is listening (see
frontend/live_updates.py) and refreshes the screens that show those
tables.

Nothing in the services has to call this: it watches the database
session.
"""

import logging
import uuid

from sqlalchemy import event, text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

CHANNEL = "clinic_changes"

# Identifies this running copy, so it can ignore its own notifications
INSTANCE_ID = uuid.uuid4().hex[:8]

_state = {"notify": None}


def _notify_postgres(session, tables):

    payload = INSTANCE_ID + "|" + ",".join(sorted(tables))

    session.connection().execute(
        text("SELECT pg_notify(:channel, :payload)"),
        {"channel": CHANNEL, "payload": payload}
    )


def _send(session, tables):

    if not tables:
        return

    try:
        _state["notify"](session, tables)

    except Exception:
        # a failed notification must never block or undo a save
        logger.warning("Could not queue the change notification",
                       exc_info=True)


def _after_flush(session, flush_context):

    tables = set()

    for obj in (*session.new, *session.dirty, *session.deleted):

        table = getattr(obj, "__table__", None)

        if table is not None:
            tables.add(table.name)

    _send(session, tables)


def _bulk(execute_state):

    # query.update(...) / query.delete(...) do not go through a flush
    if execute_state.is_update or execute_state.is_delete:

        table = getattr(execute_state.statement, "table", None)

        if table is not None:
            _send(execute_state.session, {table.name})


_LISTENERS = (
    ("after_flush", _after_flush),
    ("do_orm_execute", _bulk),
)


def install(engine=None, notify=None):

    """Start watching sessions. `notify(session, tables)` is for tests."""

    _state["notify"] = notify or _notify_postgres

    for name, function in _LISTENERS:

        if not event.contains(Session, name, function):
            event.listen(Session, name, function)


def uninstall():

    for name, function in _LISTENERS:

        if event.contains(Session, name, function):
            event.remove(Session, name, function)
