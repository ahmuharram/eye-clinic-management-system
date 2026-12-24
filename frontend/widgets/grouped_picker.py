from PyQt6.QtCore import QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QFont, QStandardItem, QStandardItemModel
from PyQt6.QtWidgets import QComboBox, QCompleter

SEARCH_ROLE = Qt.ItemDataRole.UserRole + 1
PLAIN_ROLE = Qt.ItemDataRole.UserRole + 2


class _PlainTextCompleter(QCompleter):

    """
    Searches the long text (name, code, category) but, when an entry is
    picked, puts only its plain name in the box.
    """

    def pathFromIndex(self, index):

        plain = index.data(PLAIN_ROLE)

        return plain if plain is not None else super().pathFromIndex(index)


class GroupedPicker(QComboBox):

    """
    A drop-down whose entries are grouped under headings (categories) that
    can also be searched by typing: any part of the name, code or category
    finds the entry.

        picker.set_entries([(group, text, data, extra_search_text), ...])
        picker.selected_data()   # data of the chosen entry, or None
    """

    chosen = pyqtSignal(object)

    def __init__(self, placeholder=""):
        super().__init__()

        self.setEditable(True)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMaxVisibleItems(18)

        self.lineEdit().setPlaceholderText(placeholder)

        self._search_model = QStandardItemModel(self)

        self._completer = _PlainTextCompleter(self._search_model, self)
        self._completer.setCompletionRole(SEARCH_ROLE)
        self._completer.setFilterMode(Qt.MatchFlag.MatchContains)
        self._completer.setCaseSensitivity(
            Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setCompletionMode(
            QCompleter.CompletionMode.PopupCompletion)
        self._completer.setMaxVisibleItems(14)
        self.setCompleter(self._completer)

        self._completer.activated[QModelIndex].connect(self._from_search)
        self.activated.connect(self._from_list)

    # ----------------------------------------------------------

    def set_entries(self, entries):

        """Replace everything. Entries are grouped in the order given."""

        self.blockSignals(True)

        self.clear()
        self._search_model.clear()

        bold = QFont(self.font())
        bold.setBold(True)

        last_group = object()

        for group, text, data, extra in entries:

            if group is not None and group != last_group:

                header = QStandardItem(f"{group}")
                header.setFont(bold)
                header.setFlags(Qt.ItemFlag.NoItemFlags)   # not selectable
                self.model().appendRow(header)

                last_group = group

            item = QStandardItem(("    " if group is not None else "") + text)
            item.setData(data, Qt.ItemDataRole.UserRole)
            item.setData(text, PLAIN_ROLE)
            self.model().appendRow(item)

            found = QStandardItem(text)
            found.setData(data, Qt.ItemDataRole.UserRole)
            found.setData(text, PLAIN_ROLE)
            found.setData(
                f"{text}   {f'[{group}]' if group is not None else ''} "
                f"{extra or ''}".strip(), SEARCH_ROLE
            )
            self._search_model.appendRow(found)

        self.setCurrentIndex(-1)
        self.lineEdit().clear()

        self.blockSignals(False)

    # ----------------------------------------------------------

    def _row_data(self, row):

        item = self.model().item(row)

        return None if item is None else item.data(Qt.ItemDataRole.UserRole)

    def _from_list(self, row):

        data = self._row_data(row)

        if data is None:
            return

        # show the plain name (without the indent)
        self.lineEdit().setText(
            self.model().item(row).data(PLAIN_ROLE))

        self.chosen.emit(data)

    def _from_search(self, index):

        data = index.data(Qt.ItemDataRole.UserRole)

        if data is None:
            return

        self.lineEdit().setText(index.data(PLAIN_ROLE))

        self.chosen.emit(data)

    def selected_data(self):

        """The chosen entry's data, or None if the text is not an entry."""

        text = self.lineEdit().text().strip()

        if not text:
            return None

        for row in range(self.model().rowCount()):

            item = self.model().item(row)

            if (
                item.data(Qt.ItemDataRole.UserRole) is not None
                and item.data(PLAIN_ROLE) == text
            ):
                return item.data(Qt.ItemDataRole.UserRole)

        # the long search text was typed or left in the box
        for row in range(self._search_model.rowCount()):

            found = self._search_model.item(row)

            if found.data(SEARCH_ROLE) == text:
                return found.data(Qt.ItemDataRole.UserRole)

        return None

    def clear_choice(self):

        self.setCurrentIndex(-1)
        self.lineEdit().clear()
