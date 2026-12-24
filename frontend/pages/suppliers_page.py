from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QMessageBox,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.supplier_service import (
    get_all_suppliers,
    search_suppliers
)

from frontend.widgets.data_table import DataTable

from frontend.windows.supplier_window import SupplierWindow

from frontend.windows.receive_stock_window import ReceiveStockWindow


class SuppliersPage(QWidget):

    def __init__(self):
        super().__init__()

        self.supplier_window = None
        self.receive_window = None

        self._suppliers = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        top_row = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by code, name, phone or email..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.load_suppliers)
        top_row.addWidget(self.search_input, 1)

        self.add_button = QPushButton("+ Add Supplier")
        self.add_button.clicked.connect(self.add_supplier)
        self.add_button.setVisible(can("suppliers.create"))
        top_row.addWidget(self.add_button)

        self.edit_button = QPushButton(
            "Edit" if can("suppliers.edit") else "View"
        )
        self.edit_button.clicked.connect(self.edit_selected)
        top_row.addWidget(self.edit_button)

        # Receiving stock from a supplier adds stock to inventory.
        self.receive_button = QPushButton("Receive Stock")
        self.receive_button.clicked.connect(self.open_receive_stock)
        self.receive_button.setVisible(can("inventory.stock_in"))
        top_row.addWidget(self.receive_button)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.load_suppliers)
        top_row.addWidget(self.refresh_button)

        layout.addLayout(top_row)

        self.suppliers_table = DataTable(
            ["Code", "Name", "Phone", "Email", "Address"]
        )

        header = self.suppliers_table.horizontalHeader()

        for column in (0, 2):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )

        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)

        self.suppliers_table.sort_by(1)

        self.suppliers_table.cellDoubleClicked.connect(
            lambda row, column: self.edit_selected()
        )

        layout.addWidget(self.suppliers_table, 1)

        self.load_suppliers()

    # --------------------------------------------------

    def load_suppliers(self):

        text = self.search_input.text().strip()

        db = SessionLocal()

        try:

            suppliers = (
                search_suppliers(db, text) if text
                else get_all_suppliers(db)
            )

            self._suppliers = {s.id: s for s in suppliers}

            self.suppliers_table.fill(
                [
                    [
                        s.supplier_code,
                        s.supplier_name,
                        s.phone or "",
                        s.email or "",
                        s.address or ""
                    ]
                    for s in suppliers
                ],
                [s.id for s in suppliers]
            )

        except Exception as e:

            QMessageBox.critical(self, "Error", str(e))

        finally:

            db.close()

    def add_supplier(self):

        self.supplier_window = SupplierWindow(
            None, self.load_suppliers
        )

        self.supplier_window.show()

    def edit_selected(self):

        supplier = self._suppliers.get(self.suppliers_table.selected_id())

        if supplier is None:

            QMessageBox.warning(
                self,
                "No Supplier Selected",
                "Please select a supplier first."
            )

            return

        self.supplier_window = SupplierWindow(
            supplier, self.load_suppliers
        )

        self.supplier_window.show()

    def open_receive_stock(self):

        self.receive_window = ReceiveStockWindow()

        self.receive_window.show()