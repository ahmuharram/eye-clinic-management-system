"""
"Somebody else changed this record" warning.

The screen remembers the stamp of the record when it was loaded. When the
user saves, the stamp is compared with the one in the database; if it
moved, somebody else saved in between and the save is refused with a
message instead of silently overwriting their work.

    stamp = record_stamp(row.followed_by, row.followed_at)   # on load
    check_unchanged(stamp, record_stamp(row.followed_by, row.followed_at),
                    "follow-up")                               # on save
"""


class RecordChangedError(Exception):
    pass


def record_stamp(who, when):

    """A comparable stamp: (who, exact time). Two saves, even by the same
    person on two computers, never share the exact time."""

    if when is not None:
        try:
            when = when.replace(tzinfo=None) if when.tzinfo is None \
                else when.astimezone().replace(tzinfo=None)
        except (OSError, ValueError):
            when = when.replace(tzinfo=None)

    return (who or "", when)


def check_unchanged(expected, current, what="record"):

    if expected is None or expected == current:
        return

    who, when = current

    where = f" at {when:%H:%M}" if when else ""
    by = who or "Somebody"

    raise RecordChangedError(
        f"{by} changed this {what}{where} while you were looking at it. "
        f"The list has been refreshed with their version. "
        f"Check it, then save again if you still need to."
    )
