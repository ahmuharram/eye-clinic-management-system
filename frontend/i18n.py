"""
Arabic support.

install(app) is called once from main.py, before any window is created.
When the saved language is English it does nothing.  When it is Arabic it
makes every text that Qt shows (labels, buttons, titles, table headers,
message boxes, combo items, table cells ...) go through tr() first.

The program logic keeps working with the English texts:
  * a combo box still returns "Male", "Cancelled", "Administrator" ...
    from currentText(), even though it shows the Arabic word;
  * a table cell still returns its English text from item.text().
"""

import re

from PyQt6.QtCore import Qt, QLocale, QTranslator, QLibraryInfo
from PyQt6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QCheckBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QWidget,
    QDateEdit,
)

from frontend.i18n_dict import AR, PATTERNS, DAYS, MONTHS
from frontend.preferences import get_language

ORIGINAL_ROLE = Qt.ItemDataRole.UserRole + 100

_ARABIC = False
_COMPILED = [(re.compile(p), t) for p, t in PATTERNS]

_DAY_RE = re.compile(r"\b(" + "|".join(DAYS) + r")\b")
_MONTH_RE = re.compile(r"\b(" + "|".join(MONTHS) + r")\b")
_DATE_LIKE = re.compile(
    r"^(?:[A-Z][a-z]+,? )?\d{1,2} [A-Z][a-z]+ \d{4}"
    r"|^[A-Z][a-z]+,? \d{1,2} [A-Z][a-z]+"
)
_HAS_ARABIC = re.compile(r"[؀-ۿ]")


def is_arabic():

    return _ARABIC


def _translate_one(text):

    """Translate one line. Returns None when nothing is known."""

    if text in AR:
        return AR[text]

    # "Name:" and "Name *"
    if text.endswith(":") and text[:-1].rstrip() in AR:
        return AR[text[:-1].rstrip()] + ":"

    if text.endswith("*") and text[:-1].rstrip() in AR:
        return AR[text[:-1].rstrip()] + " *"

    for regex, template in _COMPILED:

        match = regex.match(text)

        if match:

            parts = {}

            for index, value in enumerate(match.groups(), start=1):
                parts[str(index)] = translate(value)

            if callable(template):
                return template(*parts.values())

            out = template
            for key, value in parts.items():
                out = out.replace("{" + key + "}", value)

            return out

    if _DATE_LIKE.match(text):

        out = _DAY_RE.sub(lambda m: DAYS[m.group(1)], text)
        out = _MONTH_RE.sub(lambda m: MONTHS[m.group(1)], out)

        return out

    if " EGP" in text or text.endswith("EGP"):

        return re.sub(r"\bEGP\b", "ج.م", text)

    return None


def translate(text):

    """English text -> Arabic text (or the same text if unknown)."""

    if not _ARABIC or not isinstance(text, str) or not text:
        return text

    if _HAS_ARABIC.search(text):
        return text

    stripped = text.strip()

    if not stripped:
        return text

    lead = text[: len(text) - len(text.lstrip())]
    tail = text[len(text.rstrip()):]

    found = _translate_one(stripped)

    if found is not None:
        return lead + found + tail

    if "  |  " in stripped:

        parts = stripped.split("  |  ")
        new = [translate(part) for part in parts]

        if new != parts:
            return lead + "  |  ".join(new) + tail

    if "\n" in stripped:

        lines = stripped.split("\n")
        changed = False
        out = []

        for line in lines:

            new = translate(line) if line.strip() else line

            if new != line:
                changed = True

            out.append(new)

        if changed:
            return lead + "\n".join(out) + tail

    return text


# Short name used by code that wants to translate on purpose.
tr = translate


# ---------------------------------------------------------------
# Patching Qt
# ---------------------------------------------------------------

def _wrap_setter(cls, name, index=0):

    """Make cls.name(...) translate its string argument number `index`."""

    original = getattr(cls, name)

    def wrapper(self, *args, **kwargs):

        if len(args) > index and isinstance(args[index], str):
            args = list(args)
            args[index] = translate(args[index])
            args = tuple(args)

        return original(self, *args, **kwargs)

    wrapper.__name__ = name
    setattr(cls, name, wrapper)


def _wrap_init(cls):

    original = cls.__init__

    def __init__(self, *args, **kwargs):

        args = tuple(
            translate(a) if isinstance(a, str) else a for a in args
        )

        original(self, *args, **kwargs)

    cls.__init__ = __init__


def _wrap_static(cls, name, indexes):

    original = getattr(cls, name)

    def wrapper(*args, **kwargs):

        args = list(args)

        for i in indexes:
            if len(args) > i and isinstance(args[i], str):
                args[i] = translate(args[i])

        return original(*args, **kwargs)

    setattr(cls, name, staticmethod(wrapper))


def _patch_combo():

    original_add = QComboBox.addItem
    original_insert = QComboBox.insertItem
    original_text = QComboBox.currentText
    original_item_text = QComboBox.itemText
    original_find = QComboBox.findText
    original_set_item_text = QComboBox.setItemText
    original_set_text = QComboBox.setCurrentText

    def original_of(combo, index):

        value = combo.itemData(index, ORIGINAL_ROLE)

        if isinstance(value, str):
            return value

        return original_item_text(combo, index)

    def add_item(self, *args, **kwargs):

        # addItem(text, userData=None) or addItem(icon, text, userData=None)
        args = list(args)
        position = 1 if args and not isinstance(args[0], str) else 0

        if self.isEditable() or len(args) <= position:
            return original_add(self, *args, **kwargs)

        english = args[position]
        args[position] = translate(english)

        original_add(self, *args, **kwargs)

        self.setItemData(self.count() - 1, english, ORIGINAL_ROLE)

    def add_items(self, texts):

        for text in texts:
            add_item(self, text)

    def insert_item(self, index, *args, **kwargs):

        args = list(args)
        position = 1 if args and not isinstance(args[0], str) else 0

        if self.isEditable() or len(args) <= position:
            return original_insert(self, index, *args, **kwargs)

        english = args[position]
        args[position] = translate(english)

        original_insert(self, index, *args, **kwargs)

        if index < 0 or index > self.count() - 1:
            index = self.count() - 1

        self.setItemData(index, english, ORIGINAL_ROLE)

    def current_text(self):

        index = self.currentIndex()

        if not self.isEditable() and index >= 0:
            return original_of(self, index)

        return original_text(self)

    def item_text(self, index):

        if not self.isEditable() and 0 <= index < self.count():
            return original_of(self, index)

        return original_item_text(self, index)

    def find_text(self, text, *args, **kwargs):

        if not self.isEditable():

            for index in range(self.count()):

                if original_of(self, index) == text:
                    return index

        return original_find(self, text, *args, **kwargs)

    def set_item_text(self, index, text):

        if not self.isEditable():
            self.setItemData(index, text, ORIGINAL_ROLE)
            text = translate(text)

        return original_set_item_text(self, index, text)

    def set_current_text(self, text):

        if not self.isEditable():

            index = find_text(self, text)

            if index >= 0:
                self.setCurrentIndex(index)

            return

        return original_set_text(self, text)

    QComboBox.addItem = add_item
    QComboBox.addItems = add_items
    QComboBox.insertItem = insert_item
    QComboBox.currentText = current_text
    QComboBox.itemText = item_text
    QComboBox.findText = find_text
    QComboBox.setItemText = set_item_text
    QComboBox.setCurrentText = set_current_text


def _patch_table_item():

    original_init = QTableWidgetItem.__init__
    original_set_text = QTableWidgetItem.setText
    original_text = QTableWidgetItem.text

    def set_text(self, text):

        english = text

        if isinstance(text, str):
            text = translate(text)

        original_set_text(self, text)

        if isinstance(english, str) and text != english:
            self.setData(ORIGINAL_ROLE, english)

        else:
            self.setData(ORIGINAL_ROLE, None)

    def __init__(self, *args, **kwargs):

        original_init(self, *args, **kwargs)

        # QTableWidgetItem("text") is created with the text in place
        shown = original_text(self)

        if shown:
            set_text(self, shown)

    def text(self):

        english = self.data(ORIGINAL_ROLE)

        if isinstance(english, str):
            return english

        return original_text(self)

    QTableWidgetItem.__init__ = __init__
    QTableWidgetItem.setText = set_text
    QTableWidgetItem.text = text


def _patch_table_headers():

    original = QTableWidget.setHorizontalHeaderLabels

    def set_labels(self, labels):

        original(self, [translate(x) for x in labels])

    QTableWidget.setHorizontalHeaderLabels = set_labels

    original_v = QTableWidget.setVerticalHeaderLabels

    def set_v_labels(self, labels):

        original_v(self, [translate(x) for x in labels])

    QTableWidget.setVerticalHeaderLabels = set_v_labels


def _patch_list():

    original_add = QListWidget.addItem
    original_add_items = QListWidget.addItems

    def add_item(self, item):

        if isinstance(item, str):
            item = translate(item)

        return original_add(self, item)

    def add_items(self, items):

        return original_add_items(self, [translate(x) for x in items])

    QListWidget.addItem = add_item
    QListWidget.addItems = add_items


def _patch_form():

    for name in ("addRow", "insertRow"):

        original = getattr(QFormLayout, name)

        def make(original):

            def wrapper(self, *args, **kwargs):

                args = tuple(
                    translate(a) if isinstance(a, str) else a
                    for a in args
                )

                return original(self, *args, **kwargs)

            return wrapper

        setattr(QFormLayout, name, make(original))


def _patch_tabs():

    original = QTabWidget.addTab

    def add_tab(self, widget, *args):

        args = tuple(
            translate(a) if isinstance(a, str) else a for a in args
        )

        return original(self, widget, *args)

    QTabWidget.addTab = add_tab

    _wrap_setter(QTabWidget, "setTabText", 1)


def _patch_qss(rtl):

    from frontend.widgets.theme import transform_qss

    original = QWidget.setStyleSheet

    def set_style_sheet(self, text):

        if isinstance(text, str) and rtl:
            text = transform_qss(text, dark=False, rtl=True)

        original(self, text)

    QWidget.setStyleSheet = set_style_sheet


def _install_qt_translators(app):

    path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)

    for name in ("qtbase_ar", "qt_ar"):

        translator = QTranslator(app)

        if translator.load(name, path):
            app.installTranslator(translator)

            # keep a reference
            app.__dict__.setdefault("_translators", []).append(translator)


def install(app):

    """Call once, before any window is created."""

    global _ARABIC

    if get_language() != "ar":
        return

    _ARABIC = True

    QLocale.setDefault(QLocale("ar_AE"))
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    _install_qt_translators(app)

    _wrap_init(QLabel)
    _wrap_init(QPushButton)
    _wrap_init(QCheckBox)
    _wrap_init(QGroupBox)

    _wrap_setter(QLabel, "setText")
    _wrap_setter(QAbstractButton, "setText")
    _wrap_setter(QGroupBox, "setTitle")
    _wrap_setter(QWidget, "setWindowTitle")
    _wrap_setter(QWidget, "setToolTip")
    _wrap_setter(QLineEdit, "setPlaceholderText")
    _wrap_setter(QTextEdit, "setPlaceholderText")
    _wrap_setter(QPlainTextEdit, "setPlaceholderText")
    _wrap_setter(QDateEdit, "setSpecialValueText")

    _wrap_setter(QMessageBox, "setText")
    _wrap_setter(QMessageBox, "setInformativeText")

    for name in ("information", "warning", "critical", "question", "about"):
        _wrap_static(QMessageBox, name, (1, 2))

    _wrap_static(QFileDialog, "getSaveFileName", (1, 3))
    _wrap_static(QFileDialog, "getOpenFileName", (1, 3))

    for name in ("getText", "getInt", "getDouble", "getItem"):
        _wrap_static(QInputDialog, name, (1, 2))

    _patch_combo()
    _patch_table_item()
    _patch_table_headers()
    _patch_list()
    _patch_form()
    _patch_tabs()
    _patch_qss(rtl=True)