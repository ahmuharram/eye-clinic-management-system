import os
import time
from datetime import date

import pytest

pytest.importorskip("PyQt6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QApplication

from frontend.widgets.data_table import DataTable, SortableItem


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def make_rows(n):
    rows, ids = [], []
    for i in range(n):
        kind = SortableItem("New", "New")
        kind.setBackground(QColor("#eeeeee"))
        rows.append([f"P{i:05d}", f"Name {i}", ("9 min", i), kind])
        ids.append(i + 100)
    return rows, ids


def test_fill_shows_rows_ids_and_sorts_by_key(app):
    table = DataTable(["a", "b", "c", "d"])
    rows, ids = make_rows(30)
    table.fill(rows, ids)
    assert table.rowCount() == 30
    table.selectRow(3)
    assert table.selected_id() == table.item(3, 0).data(0x100)
    table.sort_by(2, ascending=False)
    assert table.item(0, 1).text() == "Name 29"


def test_same_data_is_not_rebuilt(app):
    table = DataTable(["a", "b", "c", "d"])
    rows, ids = make_rows(50)
    table.fill(rows, ids)
    first = table.item(0, 0)
    rows2, ids2 = make_rows(50)
    table.fill(rows2, ids2)
    assert table.item(0, 0) is first          # nothing was rebuilt


def test_changed_data_is_rebuilt_and_selection_kept(app):
    table = DataTable(["a", "b", "c", "d"])
    rows, ids = make_rows(50)
    table.fill(rows, ids)
    for r in range(table.rowCount()):
        if table.item(r, 0).data(0x100) == 120:
            table.selectRow(r)
    rows2, ids2 = make_rows(50)
    rows2[5][1] = "Changed"
    table.fill(rows2, ids2)
    assert table.selected_id() == 120
    assert any(table.item(r, 1).text() == "Changed" for r in range(50))


def test_a_cleared_table_is_filled_again(app):
    table = DataTable(["a", "b", "c", "d"])
    rows, ids = make_rows(10)
    table.fill(rows, ids)
    table.setRowCount(0)
    rows2, ids2 = make_rows(10)
    table.fill(rows2, ids2)
    assert table.rowCount() == 10 and table.item(0, 0) is not None


def test_empty_fill(app):
    table = DataTable(["a", "b", "c", "d"])
    rows, ids = make_rows(5)
    table.fill(rows, ids)
    table.fill([], [])
    assert table.rowCount() == 0


def test_twenty_thousand_rows_are_quick(app):
    table = DataTable(["a", "b", "c", "d"])
    table.resize(900, 600)
    table.show()
    rows, ids = make_rows(20000)
    start = time.time()
    table.fill(rows, ids)
    app.processEvents()
    assert time.time() - start < 5
