from PyQt6.QtWidgets import (
    QTableWidget,
    QTableWidgetItem,
    QHeaderView
)

from PyQt6.QtCore import Qt

import logging
import time

logger = logging.getLogger(__name__)


class SortableItem(QTableWidgetItem):

    """
    A cell that shows `text` but sorts by `key`.

    Use it for dates and numbers, which sort wrongly as text
    ("9 min" would come after "30 min", "02/01/2026" before
    "15/12/2025"). For example:

        SortableItem("16 Dec 2026  10:30", datetime(2026, 12, 16, 10, 30))
    """

    def __init__(self, text, key):

        super().__init__(text)

        self.sort_key = key

    def __lt__(self, other):

        other_key = getattr(other, "sort_key", None)

        if other_key is None:
            return super().__lt__(other)

        try:
            return self.sort_key < other_key

        except TypeError:
            return str(self.sort_key) < str(other_key)


class DataTable(QTableWidget):

    def __init__(self, headers):
        super().__init__()

        self.setColumnCount(len(headers))
        self.setHorizontalHeaderLabels(headers)

        self.setAlternatingRowColors(True)

        self.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )

        self.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )

        self.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.setSortingEnabled(True)

        self.verticalHeader().setVisible(False)

        self.horizontalHeader().setStretchLastSection(True)

        self.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch
        )

        self.setShowGrid(False)

        self.setWordWrap(False)

        self.setCornerButtonEnabled(False)

        # Keep keyboard navigation (arrow keys) working, but hide
        # the dotted focus rectangle around the current cell.
        self.setFocusPolicy(
            Qt.FocusPolicy.StrongFocus
        )

        self.setStyleSheet(
            "QTableWidget { outline: 0; }"
        )

        # Anything other than fill() that changes the table makes the
        # "nothing changed" shortcut in fill() invalid.
        self._fill_signature = None

        model = self.model()

        for signal in (
                model.dataChanged,
                model.rowsInserted,
                model.rowsRemoved,
                model.modelReset
        ):
            signal.connect(self._forget_signature)

    def _forget_signature(self, *args):

        self._fill_signature = None

    # ==================================================
    # Helpers used by the pages
    # ==================================================

    def sort_by(self, column, ascending=True):

        """Choose the column the table is sorted by."""

        self.horizontalHeader().setSortIndicator(
            column,
            Qt.SortOrder.AscendingOrder
            if ascending
            else Qt.SortOrder.DescendingOrder
        )

    @staticmethod
    def _signature(rows, ids):

        """
        A cheap fingerprint of what the table would show, used to skip
        rebuilding a table whose data did not change (the automatic
        refresh every minute usually finds nothing new).
        """

        parts = []

        for values in rows:

            line = []

            for value in values:

                if isinstance(value, QTableWidgetItem):

                    line.append((
                        value.text(),
                        value.background().color().name(),
                        value.foreground().color().name(),
                        repr(getattr(value, "sort_key", None)),
                    ))

                elif isinstance(value, tuple):
                    line.append((str(value[0]), repr(value[1])))

                else:
                    line.append("" if value is None else str(value))

            parts.append(tuple(line))

        return (tuple(parts), tuple(ids) if ids is not None else None)

    def fill(self, rows, ids=None):

        """
        Replace the table contents.

        rows: list of lists. Each value can be
                - plain text / number          -> shown as text
                - (text, sort_key)             -> shown as text, sorted by key
                - a ready-made QTableWidgetItem (for coloured cells)
        ids:  optional list of database ids; each id is stored on
              the first cell of its row (Qt.ItemDataRole.UserRole).

        Sorting is switched off while filling, otherwise rows can
        jump around while they are being inserted.

        Also: nothing is redrawn and no per-cell signals are sent while
        filling; a refresh with unchanged data does nothing; the selected
        row and the scroll position survive a rebuild.
        """

        signature = self._signature(rows, ids)

        if signature == getattr(self, "_fill_signature", None):
            return

        started = time.perf_counter()

        selected = self.selected_id() if ids is not None else None
        scroll = self.verticalScrollBar().value()

        sorting = self.isSortingEnabled()

        self.setSortingEnabled(False)
        self.setUpdatesEnabled(False)

        model = self.model()

        try:

            self.clearContents()
            self.setRowCount(len(rows))

            # no dataChanged signal per cell (each one reaches the
            # view, the accessibility layer and every connected slot)
            model.blockSignals(True)

            try:

                for row, values in enumerate(rows):

                    for column, value in enumerate(values):

                        if isinstance(value, QTableWidgetItem):

                            item = value

                        elif isinstance(value, tuple):

                            item = SortableItem(str(value[0]), value[1])

                        else:

                            item = QTableWidgetItem(
                                "" if value is None else str(value)
                            )

                        if column == 0 and ids is not None:

                            item.setData(
                                Qt.ItemDataRole.UserRole,
                                ids[row]
                            )

                        self.setItem(row, column, item)

            finally:

                model.blockSignals(False)

            if rows:

                # one signal for the whole block
                model.dataChanged.emit(
                    model.index(0, 0),
                    model.index(len(rows) - 1, self.columnCount() - 1)
                )

            self.setSortingEnabled(sorting)

        finally:

            self.setUpdatesEnabled(True)

        self._fill_signature = signature

        if selected is not None:

            for row in range(self.rowCount()):

                item = self.item(row, 0)

                if item and item.data(Qt.ItemDataRole.UserRole) == selected:
                    self.selectRow(row)
                    break

        self.verticalScrollBar().setValue(scroll)

        elapsed = time.perf_counter() - started

        if elapsed > 1.0:
            logger.warning(
                "Slow table fill: %d rows took %.1f s", len(rows), elapsed
            )

    def selected_text(self, column=0):

        """Text of the selected row in the given column, or None."""

        selected = self.selectionModel().selectedRows()

        if not selected:
            return None

        item = self.item(selected[0].row(), column)

        return item.text() if item else None

    def selected_id(self):

        """The database id stored by fill() for the selected row, or None."""

        selected = self.selectionModel().selectedRows()

        if not selected:
            return None

        item = self.item(selected[0].row(), 0)

        if not item:
            return None

        return item.data(Qt.ItemDataRole.UserRole)
