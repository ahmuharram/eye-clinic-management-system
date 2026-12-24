import csv

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.services.audit_service import (
    PAGE_SIZE,
    get_audit_entries,
    get_audit_filter_values,
)
from frontend.widgets.data_table import DataTable, SortableItem

# Friendly names for the technical action codes
ACTION_NAMES = {
    "LOGIN": "Signed in",
    "LOGOUT": "Signed out",
    "LOGIN_FAILED": "Failed sign-in",
    "LOGIN_BLOCKED": "Sign-in blocked",
    "ACCOUNT_LOCKED": "Account locked",
    "PASSWORD_CHANGED": "Password changed",
    "PASSWORD_RESET": "Password reset",
    "USER_CREATED": "User created",
    "USER_UPDATED": "User updated",
    "USER_DELETED": "User deleted",
    "PATIENT_CREATED": "Patient added",
    "PATIENT_UPDATED": "Patient edited",
    "PATIENT_DELETED": "Patient deleted",
    "PATIENT_ARCHIVED": "Patient archived",
    "PATIENT_RESTORED": "Patient restored",
    "SCREEN_LOCKED": "Screen locked",
    "SCREEN_UNLOCKED": "Screen unlocked",
    "VISIT_CREATED": "Visit recorded",
    "DOCTOR_CREATED": "Doctor added",
    "DOCTOR_UPDATED": "Doctor edited",
    "DOCTOR_SCHEDULE_UPDATED": "Doctor schedule changed",
    "DOCTOR_TIME_OFF_ADDED": "Time off added",
    "DOCTOR_TIME_OFF_DELETED": "Time off removed",
    "APPOINTMENT_CREATED": "Appointment booked",
    "APPOINTMENT_UPDATED": "Appointment changed",
    "APPOINTMENT_DELETED": "Appointment deleted",
    "INVOICE_CREATED": "Invoice created",
    "INVOICE_ITEM_ADDED": "Invoice item added",
    "INVOICE_ITEM_REMOVED": "Invoice item removed",
    "INVOICE_STATUS_CHANGED": "Invoice status changed",
    "PAYMENT_ADDED": "Payment received",
    "PAYMENT_REFUNDED": "Payment refunded",
    "INVOICE_DISCOUNT": "Invoice discount",
    "INVENTORY_CATEGORY_CREATED": "Inventory category added",
    "INVENTORY_ITEM_CREATED": "Inventory item added",
    "INVENTORY_ITEM_UPDATED": "Inventory item edited",
    "STOCK_IN": "Stock received",
    "STOCK_OUT": "Stock issued",
    "STOCK_WRITE_OFF": "Stock written off",
    "QUEUE_CHECK_IN": "Patient checked in",
    "QUEUE_CALLED": "Patient called in",
    "QUEUE_FINISHED": "Consultation finished",
    "QUEUE_RETURNED": "Patient sent back to waiting",
    "QUEUE_LEFT": "Patient left the queue",
    "QUEUE_URGENT": "Queue urgency changed",
    "QUEUE_DOCTOR": "Queue doctor changed",
    "SUPPLIER_CREATED": "Supplier added",
    "SUPPLIER_UPDATED": "Supplier edited",
    "CLINIC_INFO_UPDATED": "Clinic details changed",
    "PRICE_CREATED": "Price list: service added",
    "PRICE_UPDATED": "Price list: service changed",
    "DRAWER_HANDOVER": "Cash drawer handed over",
    "HANDOVER_LOGIN_FAILED": "Handover: wrong username or password",
    "DOCTOR_PAID": "Doctor paid from the drawer",
    "DOCTOR_ADJUSTMENT": "Doctor account adjusted",
    "DOCTOR_RATES_CHANGED": "Doctor percentages changed",
    "DOCTOR_PACKAGE_SET": "Operation package set",
    "DOCTOR_PACKAGE_DELETED": "Operation package deleted",
    "LINE_DOCTOR_SET": "Invoice line given to a doctor",
    "ACCOUNT_OPENING_SET": "Opening balances set",
    "EXPENSE_ADDED": "Expense added",
    "EXPENSE_DELETED": "Expense deleted",
    "EMPLOYEE_ADDED": "Employee added",
    "EMPLOYEE_UPDATED": "Employee edited",
    "SALARY_PAID": "Salary paid",
    "ATTENDANCE_IN": "Employee checked in",
    "ATTENDANCE_OUT": "Employee checked out",
    "CONTRACT_SAVED": "Contract saved",
    "CONTRACT_PRICE_SET": "Contract price changed",
    "INVOICE_CONTRACT_SET": "Invoice contract changed",
    "CLAIM_CREATED": "Claim created",
    "CLAIM_INVOICE_REMOVED": "Invoice taken out of a claim",
    "CLAIM_COLLECTED": "Claim money received",
    "CLAIM_CLOSED": "Claim closed",
    "FILE_ADDED": "Patient file added",
    "FILE_DELETED": "Patient file deleted",
}

# Rows with these actions get a coloured action cell
from frontend.widgets.theme import DANGER, ORANGE, SUCCESS, WARNING  # noqa: E402

ACTION_COLOURS = {
    "LOGIN_FAILED": DANGER,
    "LOGIN_BLOCKED": DANGER,
    "ACCOUNT_LOCKED": DANGER,
    "PATIENT_DELETED": DANGER,
    "USER_DELETED": DANGER,
    "APPOINTMENT_DELETED": ORANGE,
    "PASSWORD_RESET": WARNING,
    "PASSWORD_CHANGED": WARNING,
    "INVOICE_STATUS_CHANGED": WARNING,
    "PAYMENT_REFUNDED": DANGER,
    "STOCK_WRITE_OFF": DANGER,
    "INVOICE_DISCOUNT": WARNING,
    "LOGIN": SUCCESS,
}


def action_name(code):

    return ACTION_NAMES.get(code) or (code or "").replace("_", " ").title()


class AuditLogPage(QWidget):

    def __init__(self):
        super().__init__()

        self.entries = []
        self.has_more = False

        layout = QVBoxLayout(self)

        title = QLabel("Audit Log")
        title.setObjectName("page_title")
        layout.addWidget(title)

        hint = QLabel(
            "Who did what, and when. Entries cannot be edited or deleted."
        )
        hint.setObjectName("secondary_text")
        layout.addWidget(hint)

        # ---------- filters ----------
        filters = QHBoxLayout()

        self.user_combo = QComboBox()
        self.action_combo = QComboBox()

        self.period_combo = QComboBox()
        self.period_combo.addItem("All time", None)
        self.period_combo.addItem("Today", "today")
        self.period_combo.addItem("Last 7 days", "7")
        self.period_combo.addItem("Last 30 days", "30")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search the details...")
        self.search_input.setClearButtonEnabled(True)

        filters.addWidget(self.user_combo)
        filters.addWidget(self.action_combo)
        filters.addWidget(self.period_combo)
        filters.addWidget(self.search_input, 1)

        self.export_button = QPushButton("Export CSV")
        filters.addWidget(self.export_button)

        layout.addLayout(filters)

        # ---------- table ----------
        self.table = DataTable(
            ["Time", "User", "Action", "Record", "Details"]
        )
        self.table.horizontalHeader().setSectionResizeMode(
            4, self.table.horizontalHeader().ResizeMode.Stretch
        )
        layout.addWidget(self.table, 1)

        bottom = QHBoxLayout()

        self.count_label = QLabel("")
        self.count_label.setObjectName("secondary_text")
        bottom.addWidget(self.count_label, 1)

        self.more_button = QPushButton("Show more")
        self.more_button.setVisible(False)
        bottom.addWidget(self.more_button)

        layout.addLayout(bottom)

        # typing waits a moment so every key does not query the database
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(350)
        self._search_timer.timeout.connect(self.reload)

        self.search_input.textChanged.connect(self._search_timer.start)
        self.user_combo.currentIndexChanged.connect(self.reload)
        self.action_combo.currentIndexChanged.connect(self.reload)
        self.period_combo.currentIndexChanged.connect(self.reload)
        self.more_button.clicked.connect(self.show_more)
        self.export_button.clicked.connect(self.export_csv)

        self._loading_filters = False

        self.refresh()

    # ----------------------------------------------------------

    def _load_filter_values(self):

        """Fill the user and action boxes, keeping the current choice."""

        db = SessionLocal()

        try:
            users, actions = get_audit_filter_values(db)
        finally:
            db.close()

        self._loading_filters = True

        for combo, all_text, values, label in (
            (self.user_combo, "All users", users, str),
            (self.action_combo, "All actions", actions, action_name),
        ):

            current = combo.currentData()

            combo.blockSignals(True)
            combo.clear()
            combo.addItem(all_text, None)

            for value in values:
                combo.addItem(label(value), value)

            combo.setCurrentIndex(max(0, combo.findData(current)))
            combo.blockSignals(False)

        self._loading_filters = False

    def _fetch(self, offset):

        db = SessionLocal()

        try:
            return get_audit_entries(
                db,
                username=self.user_combo.currentData(),
                action=self.action_combo.currentData(),
                period=self.period_combo.currentData(),
                text=self.search_input.text(),
                limit=PAGE_SIZE,
                offset=offset,
            )
        finally:
            db.close()

    def refresh(self):

        """Called when the page opens and when another PC logs something."""

        self._load_filter_values()
        self.reload()

    def reload(self):

        if self._loading_filters:
            return

        try:
            self.entries, self.has_more = self._fetch(0)
        except Exception as error:
            QMessageBox.warning(self, "Audit Log", str(error))
            return

        self._render()

    def show_more(self):

        try:
            more, self.has_more = self._fetch(len(self.entries))
        except Exception as error:
            QMessageBox.warning(self, "Audit Log", str(error))
            return

        self.entries += more

        self._render()

    def _render(self):

        rows = []

        for entry in self.entries:

            when = entry.created_at

            time_item = SortableItem(
                when.astimezone().strftime("%d/%m/%Y  %H:%M:%S")
                if when else "",
                when.timestamp() if when else 0,
            )

            action_item = SortableItem(
                action_name(entry.action), entry.action or ""
            )

            colours = ACTION_COLOURS.get(entry.action)

            if colours:
                from PyQt6.QtGui import QBrush, QColor
                action_item.setBackground(QBrush(QColor(colours[0])))
                action_item.setForeground(QBrush(QColor(colours[1])))

            record = (
                f"{entry.entity} #{entry.entity_id}"
                if entry.entity and entry.entity_id is not None
                else (entry.entity or "")
            )

            rows.append([
                time_item,
                entry.username or "",
                action_item,
                record,
                entry.details or "",
            ])

        # keep the selected row and scroll position
        scroll = self.table.verticalScrollBar().value()
        selected = self.table.selected_text(0)

        self.table.fill(rows)

        if selected:
            for row in range(self.table.rowCount()):
                if self.table.item(row, 0).text() == selected:
                    self.table.selectRow(row)
                    break

        self.table.verticalScrollBar().setValue(scroll)

        self.more_button.setVisible(self.has_more)

        self.count_label.setText(
            f"{len(self.entries)} entries shown"
            + ("  (more available)" if self.has_more else "")
        )

    # ----------------------------------------------------------

    def export_csv(self):

        path, _ = QFileDialog.getSaveFileName(
            self, "Export audit log", "audit_log.csv", "CSV files (*.csv)"
        )

        if not path:
            return

        try:

            # everything that matches the filters, not only what is shown
            everything, offset = [], 0

            while True:
                page, more = self._fetch(offset)
                everything += page
                offset += len(page)
                if not more or not page:
                    break

            with open(path, "w", newline="", encoding="utf-8-sig") as file:

                writer = csv.writer(file)
                writer.writerow(
                    ["Time", "User", "Action", "Entity", "Entity ID",
                     "Details"]
                )

                for e in everything:
                    writer.writerow([
                        e.created_at.astimezone().strftime(
                            "%Y-%m-%d %H:%M:%S") if e.created_at else "",
                        e.username or "", action_name(e.action),
                        e.entity or "", e.entity_id if e.entity_id
                        is not None else "", e.details or "",
                    ])

            QMessageBox.information(
                self, "Export audit log",
                f"Saved {len(everything)} entries."
            )

        except Exception as error:
            QMessageBox.warning(self, "Export audit log", str(error))
