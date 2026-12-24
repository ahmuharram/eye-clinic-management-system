from datetime import date

from PyQt6.QtCore import QDate, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QWidget,
)

NO_DATE = QDate(2000, 1, 1)


class FilterBar(QWidget):

    """
    A row of extra filters under a search box.

        bar = FilterBar()
        bar.add_choice("gender", "Gender", [("Male", "Male"), ...])
        bar.add_number_range("age", "Age", maximum=120)
        bar.add_date_range("when", "Date")
        bar.changed.connect(page.reload)

        bar.value("gender")   -> chosen data, or None for "All"
        bar.value("age")      -> (low, high), each None when not set
        bar.value("when")     -> (from_date, to_date), each None when not set
    """

    changed = pyqtSignal()

    def __init__(self):
        super().__init__()

        self._widgets = {}
        self._kinds = {}

        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(0, 0, 0, 0)
        self._row.setSpacing(8)

        self._clear_button = QPushButton("Clear filters")
        self._clear_button.setVisible(False)
        self._clear_button.clicked.connect(self.clear)

        self._row.addStretch(1)
        self._row.addWidget(self._clear_button)

    # ----------------------------------------------------------

    def _insert(self, *widgets):

        # before the stretch and the clear button
        position = self._row.count() - 2

        for widget in widgets:
            self._row.insertWidget(position, widget)
            position += 1

    def _touched(self):

        self._clear_button.setVisible(self.active())
        self.changed.emit()

    # ----------------------------------------------------------

    def add_choice(self, key, label, options):

        """options: list of (text, data). "All" is added first."""

        combo = QComboBox()
        combo.addItem(f"{label}: All", None)

        for text, data in options:
            combo.addItem(text, data)

        combo.currentIndexChanged.connect(lambda _: self._touched())

        self._widgets[key] = combo
        self._kinds[key] = "choice"
        self._insert(combo)

        return combo

    def set_choices(self, key, options):

        """Replace the options of a choice (keeps the selection if it can)."""

        combo = self._widgets[key]
        label = combo.itemText(0)
        current = combo.currentData()

        combo.blockSignals(True)
        combo.clear()
        combo.addItem(label, None)

        for text, data in options:
            combo.addItem(text, data)

        combo.setCurrentIndex(max(0, combo.findData(current)))
        combo.blockSignals(False)

    def add_number_range(self, key, label, maximum=1_000_000, decimals=0):

        """Two boxes, from and to; the lowest value means "no limit"."""

        low, high = self._number_box(decimals, maximum), \
            self._number_box(decimals, maximum)

        low.setPrefix("from ")
        high.setPrefix("to ")

        for box in (low, high):
            box.setSpecialValueText("any")
            box.valueChanged.connect(lambda _: self._touched())

        caption = QLabel(label)

        self._widgets[key] = (low, high)
        self._kinds[key] = "number"
        self._insert(caption, low, high)

    @staticmethod
    def _number_box(decimals, maximum):

        if decimals:
            box = QDoubleSpinBox()
            box.setDecimals(decimals)
        else:
            box = QSpinBox()

        box.setRange(0, maximum)
        box.setValue(0)

        return box

    def add_date_range(self, key, label):

        start, end = QDateEdit(), QDateEdit()

        for edit, prefix in ((start, "from "), (end, "to ")):
            edit.setCalendarPopup(True)
            edit.setDisplayFormat(f"'{prefix}'dd/MM/yyyy")
            edit.setMinimumDate(NO_DATE)
            edit.setSpecialValueText(f"{prefix}any date")
            edit.setDate(NO_DATE)
            edit.dateChanged.connect(lambda _: self._touched())

        caption = QLabel(label)

        self._widgets[key] = (start, end)
        self._kinds[key] = "date"
        self._insert(caption, start, end)

    # ----------------------------------------------------------

    def value(self, key):

        kind = self._kinds[key]
        widget = self._widgets[key]

        if kind == "choice":
            return widget.currentData()

        if kind == "number":
            low, high = widget
            return (
                low.value() if low.value() > 0 else None,
                high.value() if high.value() > 0 else None,
            )

        start, end = widget

        def pick(edit):
            qdate = edit.date()
            return None if qdate == NO_DATE else qdate.toPyDate()

        return pick(start), pick(end)

    def active(self):

        for key, kind in self._kinds.items():

            value = self.value(key)

            if kind == "choice" and value is not None:
                return True

            if kind in ("number", "date") and any(
                    v is not None for v in value):
                return True

        return False

    def clear(self):

        for key, kind in self._kinds.items():

            widget = self._widgets[key]

            widget_list = widget if isinstance(widget, tuple) else (widget,)

            for w in widget_list:
                w.blockSignals(True)

            if kind == "choice":
                widget.setCurrentIndex(0)
            elif kind == "number":
                for box in widget:
                    box.setValue(0)
            else:
                for edit in widget:
                    edit.setDate(NO_DATE)

            for w in widget_list:
                w.blockSignals(False)

        self._touched()

    # ----------------------------------------------------------

    def matches_number(self, key, number):

        """True if `number` is inside the range (a missing number only
        passes when no limit is set)."""

        low, high = self.value(key)

        if low is None and high is None:
            return True

        if number is None:
            return False

        return (low is None or number >= low) and \
               (high is None or number <= high)

    def matches_date(self, key, day):

        low, high = self.value(key)

        if low is None and high is None:
            return True

        if day is None:
            return False

        if hasattr(day, "date"):
            day = day.date()

        return (low is None or day >= low) and (high is None or day <= high)
