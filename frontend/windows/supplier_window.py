from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QLineEdit,
    QPushButton,
    QMessageBox
)

from backend.database.db import SessionLocal

from backend.security.authorization import can

from backend.services.supplier_service import (
    create_supplier,
    update_supplier
)

from frontend.widgets.theme import light_palette


class SupplierWindow(QWidget):

    """Add a supplier (supplier=None) or view/edit an existing one."""

    def __init__(self, supplier=None, on_saved=None):

        super().__init__()

        self.supplier = supplier
        self.on_saved = on_saved

        self.is_new = supplier is None

        self.can_save = can(
            "suppliers.create" if self.is_new else "suppliers.edit"
        )

        self.setPalette(light_palette())

        self.setWindowTitle(
            "New Supplier" if self.is_new else supplier.supplier_name
        )

        self.resize(520, 340)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 25, 25, 25)
        layout.setSpacing(10)

        title = QLabel(
            "New Supplier" if self.is_new else "Supplier Details"
        )
        title.setObjectName("page_title")
        layout.addWidget(title)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(8)

        form.addWidget(QLabel("Supplier Code"), 0, 0)
        self.code_input = QLineEdit(
            "Generated automatically" if self.is_new
            else supplier.supplier_code
        )
        self.code_input.setReadOnly(True)
        form.addWidget(self.code_input, 0, 1)

        form.addWidget(QLabel("Name *"), 1, 0)
        self.name_input = QLineEdit()
        form.addWidget(self.name_input, 1, 1)

        form.addWidget(QLabel("Phone"), 2, 0)
        self.phone_input = QLineEdit()
        form.addWidget(self.phone_input, 2, 1)

        form.addWidget(QLabel("Email"), 3, 0)
        self.email_input = QLineEdit()
        form.addWidget(self.email_input, 3, 1)

        form.addWidget(QLabel("Address"), 4, 0)
        self.address_input = QLineEdit()
        form.addWidget(self.address_input, 4, 1)

        layout.addLayout(form)
        layout.addStretch()

        if not self.is_new:
            self.name_input.setText(supplier.supplier_name or "")
            self.phone_input.setText(supplier.phone or "")
            self.email_input.setText(supplier.email or "")
            self.address_input.setText(supplier.address or "")

        if not self.can_save:

            for field in (
                    self.name_input,
                    self.phone_input,
                    self.email_input,
                    self.address_input
            ):
                field.setReadOnly(True)

        buttons = QHBoxLayout()
        buttons.addStretch()

        close_button = QPushButton("Cancel" if self.can_save else "Close")
        close_button.clicked.connect(self.close)
        buttons.addWidget(close_button)

        self.save_button = QPushButton("Save")
        self.save_button.clicked.connect(self.save)
        self.save_button.setVisible(self.can_save)
        buttons.addWidget(self.save_button)

        layout.addLayout(buttons)

    def save(self):

        name = self.name_input.text().strip()

        if not name:

            QMessageBox.warning(
                self, "Validation Error", "Supplier name is required."
            )

            self.name_input.setFocus()

            return

        values = dict(
            supplier_name=name,
            phone=self.phone_input.text(),
            email=self.email_input.text(),
            address=self.address_input.text()
        )

        db = SessionLocal()

        try:

            if self.is_new:
                create_supplier(db=db, **values)
            else:
                update_supplier(
                    db=db, supplier_id=self.supplier.id, **values
                )

        except Exception as e:

            db.rollback()

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        if self.on_saved:
            self.on_saved()

        QMessageBox.information(self, "Saved", "Supplier saved.")

        self.close()