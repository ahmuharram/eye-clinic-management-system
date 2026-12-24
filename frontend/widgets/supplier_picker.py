from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services.supplier_service import get_supplier_choices
from frontend.widgets.grouped_picker import PLAIN_ROLE, GroupedPicker


class SupplierPicker(QWidget):

    """
    Choose a supplier from the Suppliers list: search by name, code, phone
    or e-mail, press "+" to create a new one, or leave it empty.
    """

    def __init__(self):
        super().__init__()

        self.new_window = None
        self.legacy_text = ""

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)

        self.picker = GroupedPicker(
            "Search by name, code or phone - or leave empty"
        )
        row.addWidget(self.picker, 1)

        self.clear_button = QPushButton("✕")
        self.clear_button.setToolTip("No supplier")
        self.clear_button.setFixedWidth(34)
        self.clear_button.clicked.connect(self.picker.clear_choice)
        row.addWidget(self.clear_button)

        self.new_button = QPushButton("+")
        self.new_button.setToolTip("Add a new supplier")
        self.new_button.setFixedWidth(34)
        self.new_button.clicked.connect(self.add_supplier)
        self.new_button.setVisible(can("suppliers.create"))
        row.addWidget(self.new_button)

        self.known_ids = set()
        self.reload()

    # ----------------------------------------------------------

    def reload(self, select_id=None):

        db = SessionLocal()

        try:
            choices = get_supplier_choices(db)
        except Exception:
            choices = []
        finally:
            db.close()

        self.known_ids = {c["id"] for c in choices}

        keep = select_id if select_id is not None else self.supplier_id()
        keep_text = self.picker.lineEdit().text()

        self.picker.set_entries([
            (
                None,
                f"{c['name']}  ({c['code']})",
                c["id"],
                f"{c['phone']} {c['email']}".strip(),
            )
            for c in choices
        ])

        if keep is not None:
            self.set_supplier(keep)
        else:
            self.picker.lineEdit().setText(keep_text)

    def set_supplier(self, supplier_id, legacy_name=""):

        """Show a supplier by id; `legacy_name` is an old typed-in name."""

        self.legacy_text = legacy_name or ""

        for row in range(self.picker.model().rowCount()):

            item = self.picker.model().item(row)

            if (
                supplier_id is not None
                and item.data(Qt.ItemDataRole.UserRole) == supplier_id
            ):
                self.picker.lineEdit().setText(item.data(PLAIN_ROLE))
                return

        # not in the list: an old free-text supplier from before the link
        self.picker.lineEdit().setText(self.legacy_text)

    def supplier_id(self):

        return self.picker.selected_data()

    def value(self):

        """
        (supplier_id, supplier_text) to give to the service.

        Raises ValueError if text was typed that is not a supplier.
        """

        supplier_id = self.supplier_id()

        text = self.picker.lineEdit().text().strip()

        if supplier_id is not None:
            return supplier_id, ""

        if not text:
            return None, ""

        if text == self.legacy_text.strip():
            return None, text            # an old name, left unchanged

        raise ValueError(
            "Choose the supplier from the list, press + to add a new "
            "one, or clear the box."
        )

    def set_read_only(self, read_only):

        self.picker.setEnabled(not read_only)
        self.clear_button.setVisible(not read_only)
        self.new_button.setVisible(not read_only and can("suppliers.create"))

    # ----------------------------------------------------------

    def add_supplier(self):

        from frontend.windows.supplier_window import SupplierWindow

        before = set(self.known_ids)

        def saved():

            self.reload()

            added = self.known_ids - before

            if added:
                self.reload(select_id=max(added))

        self.new_window = SupplierWindow(on_saved=saved)
        self.new_window.show()
