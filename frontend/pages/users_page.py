from datetime import datetime, timezone

from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLineEdit,
    QComboBox,
    QPushButton,
    QLabel,
    QMessageBox,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.services.user_service import (
    get_all_users,
    get_user_by_id,
    update_user,
    VALID_ROLES
)

from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.filter_bar import FilterBar

from frontend.windows.add_user_window import AddUserWindow

from frontend.widgets.theme import USER_STATUS_COLORS

from frontend.windows.user_details_window import UserDetailsWindow


STATUS_COLORS = USER_STATUS_COLORS


class UsersPage(QWidget):

    def __init__(self, current_user):
        super().__init__()

        self.current_user = current_user

        self.add_window = None
        self.details_window = None

        # Plain copies of the accounts, so typing in the search box
        # never touches the database.
        self._users = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        top_row = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by username or role..."
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self.apply_filter)
        top_row.addWidget(self.search_input, 1)

        self.role_combo = QComboBox()
        self.role_combo.addItem("All roles", None)

        for role in VALID_ROLES:
            self.role_combo.addItem(role, role)

        self.role_combo.currentIndexChanged.connect(self.apply_filter)
        top_row.addWidget(self.role_combo)

        self.count_label = QLabel("")
        self.count_label.setObjectName("secondary_text")
        top_row.addWidget(self.count_label)

        self.add_button = QPushButton("+ Add User")
        self.add_button.clicked.connect(self.add_user)
        top_row.addWidget(self.add_button)

        self.edit_button = QPushButton("Edit / Reset Password")
        self.edit_button.clicked.connect(self.open_selected)
        top_row.addWidget(self.edit_button)

        self.status_button = QPushButton("Deactivate")
        self.status_button.clicked.connect(self.toggle_status)
        top_row.addWidget(self.status_button)

        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.load_users)
        top_row.addWidget(self.refresh_button)

        layout.addLayout(top_row)

        self.filter_bar = FilterBar()
        self.filter_bar.add_choice(
            "status", "Status",
            [("Active", "Active"), ("Inactive", "Inactive"),
             ("Locked", "Locked")]
        )
        self.filter_bar.add_date_range("created", "Created")
        self.filter_bar.changed.connect(self.apply_filter)
        layout.addWidget(self.filter_bar)

        self.users_table = DataTable(
            ["Username", "Role", "Status", "Created"]
        )

        header = self.users_table.horizontalHeader()

        for column in (1, 2, 3):
            header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.ResizeToContents
            )

        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)

        self.users_table.sort_by(0)

        self.users_table.cellDoubleClicked.connect(
            lambda row, column: self.open_selected()
        )

        self.users_table.itemSelectionChanged.connect(
            self.update_status_button
        )

        layout.addWidget(self.users_table, 1)

        self.load_users()

    # ==================================================

    @staticmethod
    def _status_of(user):

        if not user.active:
            return "Inactive"

        locked_until = user.locked_until

        if locked_until is not None:

            # The database returns timezone-aware values; a value without
            # a timezone is taken to be UTC.
            if locked_until.tzinfo is None:
                locked_until = locked_until.replace(tzinfo=timezone.utc)

            if locked_until > datetime.now(timezone.utc):
                return "Locked"

        return "Active"

    def load_users(self):

        db = SessionLocal()

        try:

            self._users = [
                {
                    "id": user.id,
                    "username": user.username,
                    "role": user.role,
                    "status": self._status_of(user),
                    "created": user.created_at
                }
                for user in get_all_users(db)
            ]

        except Exception as e:

            QMessageBox.critical(self, "Error", str(e))

            return

        finally:

            db.close()

        self.apply_filter()

    def apply_filter(self):

        text = self.search_input.text().strip().lower()
        wanted_role = self.role_combo.currentData()

        rows = []
        ids = []

        for user in self._users:

            if wanted_role and user["role"] != wanted_role:
                continue

            wanted_status = self.filter_bar.value("status")

            if wanted_status and user["status"] != wanted_status:
                continue

            if not self.filter_bar.matches_date("created", user["created"]):
                continue

            if text and text not in (
                f"{user['username']} {user['role']}".lower()
            ):
                continue

            status_item = SortableItem(user["status"], user["status"])

            background, foreground = STATUS_COLORS[user["status"]]

            status_item.setBackground(QColor(background))
            status_item.setForeground(QColor(foreground))

            created = user["created"]

            rows.append(
                [
                    user["username"],
                    user["role"],
                    status_item,
                    SortableItem(
                        created.strftime("%d/%m/%Y") if created else "",
                        created.timestamp() if created else 0
                    )
                ]
            )

            ids.append(user["id"])

        self.users_table.fill(rows, ids)

        self.count_label.setText(f"{len(rows)} shown")

        self.update_status_button()

    def _selected_user(self):

        user_id = self.users_table.selected_id()

        for user in self._users:

            if user["id"] == user_id:
                return user

        return None

    def update_status_button(self):

        user = self._selected_user()

        self.status_button.setText(
            "Activate"
            if user and user["status"] == "Inactive"
            else "Deactivate"
        )

    # ==================================================
    # ACTIONS
    # ==================================================

    def add_user(self):

        self.add_window = AddUserWindow(
            self.current_user, self.load_users
        )

        self.add_window.show()

    def _need_selection(self):

        user = self._selected_user()

        if user is None:

            QMessageBox.warning(
                self,
                "No User Selected",
                "Please select a user first."
            )

        return user

    def open_selected(self):

        selected = self._need_selection()

        if selected is None:
            return

        db = SessionLocal()

        try:

            user = get_user_by_id(db, selected["id"])

            if not user:

                QMessageBox.warning(self, "Error", "User not found.")

                return

            self.details_window = UserDetailsWindow(
                self.current_user, user, self.load_users
            )

            self.details_window.show()

        finally:

            db.close()

    def toggle_status(self):

        selected = self._need_selection()

        if selected is None:
            return

        activate = selected["status"] == "Inactive"

        if not activate:

            answer = QMessageBox.question(
                self,
                "Deactivate User",
                f"Deactivate {selected['username']}?\n\n"
                "They will no longer be able to sign in."
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

        db = SessionLocal()

        try:

            update_user(
                db=db,
                current_user=self.current_user,
                user_id=selected["id"],
                username=selected["username"],
                role=selected["role"],
                active=activate
            )

        except Exception as e:

            db.rollback()

            QMessageBox.warning(self, "User", str(e))

            return

        finally:

            db.close()

        self.load_users()
