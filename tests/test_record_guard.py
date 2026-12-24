from datetime import datetime

import pytest

from backend.database.record_guard import (
    RecordChangedError,
    check_unchanged,
    record_stamp,
)


def test_same_stamp_is_accepted():
    stamp = record_stamp("sara", datetime(2026, 1, 5, 10, 30, 0))
    check_unchanged(stamp, record_stamp("sara", datetime(2026, 1, 5, 10, 30, 0)))


def test_no_stamp_means_nothing_to_compare():
    check_unchanged(None, ("someone", datetime(2026, 1, 5, 10, 30)))


def test_a_newer_save_by_somebody_else_is_refused():
    seen = record_stamp("sara", datetime(2026, 1, 5, 10, 30, 0))
    now = record_stamp("omar", datetime(2026, 1, 5, 10, 31, 0))

    with pytest.raises(RecordChangedError, match="omar changed this invoice"):
        check_unchanged(seen, now, "invoice")


def test_empty_name_is_called_somebody():
    seen = record_stamp("", None)
    now = record_stamp(None, datetime(2026, 1, 5, 10, 31, 0))

    with pytest.raises(RecordChangedError, match="Somebody changed this record"):
        check_unchanged(seen, now)
