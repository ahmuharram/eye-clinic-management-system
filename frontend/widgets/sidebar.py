from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QFrame,
    QScrollArea,
    QHBoxLayout,
    QWidget,
    QPushButton,
    QVBoxLayout,
    QLabel
)
from backend.utils.paths import resource_path
from backend.utils.permissions import has_permission
from frontend.widgets.theme import TEXT


class Sidebar(QWidget):

    def __init__(self, role):
        super().__init__()
        self.role = role
        self.setObjectName("sidebar")

        self.menu_buttons = {}

        layout = QVBoxLayout()
        self.setLayout(layout)

        layout.addWidget(self._build_brand())

        # The menu scrolls when the window is too short for all of it, so
        # nothing is ever squashed to zero height.
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            " QScrollArea > QWidget > QWidget { background: transparent; }"
            " QScrollBar:vertical { width: 6px; background: transparent; }"
            " QScrollBar::handle:vertical { background: #64748B;"
            " border-radius: 3px; min-height: 24px; }"
            " QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical"
            " { height: 0; }")

        holder = QWidget()
        holder.setObjectName("sidebar_menu")
        menu_layout = QVBoxLayout(holder)
        menu_layout.setContentsMargins(0, 0, 0, 0)

        scroll.setWidget(holder)
        layout.addWidget(scroll, 1)

        menu_items = [
            ("dashboard", "🏠 Dashboard"),
            ("patients", "👤 Patients"),
            ("doctors", "🩺 Doctors"),
            ("appointments", "📅 Appointments"),
            ("waiting", "🪑 Waiting Room"),
            ("staff", "🕘 Staff Attendance"),
            ("inventory", "📦 Inventory"),
            ("transactions", "📋 Transactions"),
            ("suppliers", "🚚 Suppliers"),
            ("billing", "💵 Billing"),
            ("drawer", "💰 Cash Drawer"),
            ("accounts", "🧮 Accounts"),
            ("reports", "📊 Reports"),
            ("users", "👥 Users"),
            ("audit", "🛡 Audit Log"),
            ("settings", "⚙ Settings")
        ]

        for key, text in menu_items:

            btn = QPushButton(text)

            btn.setObjectName("menu_button")

            if key == "dashboard":
                btn.setProperty("active", True)

            self.menu_buttons[key] = btn

            if has_permission(self.role, key):
                menu_layout.addWidget(btn)

        menu_layout.addStretch()

        feedback_btn = QPushButton("📨 Send Feedback")
        feedback_btn.setObjectName("logout_button")
        feedback_btn.setToolTip("Create a file with the logs to send to the developer")
        layout.addWidget(feedback_btn)
        self.feedback_button = feedback_btn

        lock_btn = QPushButton("🔒 Lock")
        lock_btn.setObjectName("logout_button")
        lock_btn.setToolTip("Lock the screen (Ctrl+L)")
        layout.addWidget(lock_btn)
        self.lock_button = lock_btn

        autolock_btn = QPushButton("⏱ Auto-lock")
        autolock_btn.setObjectName("logout_button")
        autolock_btn.setToolTip("Lock the screen after some idle minutes")
        layout.addWidget(autolock_btn)
        self.autolock_button = autolock_btn

        logout_btn = QPushButton("🚪 Logout")
        logout_btn.setObjectName("logout_button")

        layout.addWidget(logout_btn)

        self.logout_button = logout_btn

    @staticmethod
    def _build_brand():

        """The clinic logo and name at the top of the menu."""

        brand = QWidget()

        row = QHBoxLayout(brand)
        row.setContentsMargins(14, 16, 14, 16)
        row.setSpacing(10)

        row.addStretch()

        pixmap = QPixmap(
            str(resource_path("frontend/resources/logo_icon.png"))
        )

        if not pixmap.isNull():

            logo = QLabel()
            logo.setPixmap(
                pixmap.scaledToHeight(
                    44, Qt.TransformationMode.SmoothTransformation
                )
            )
            row.addWidget(logo)

        name = QLabel("EyeClinic")

        # dark text on the light menu, light text on the dark one
        name.setStyleSheet(
            f"color: {TEXT}; font-size: 22px; font-weight: 700;"
            " background: transparent;"
        )
        row.addWidget(name)

        row.addStretch()

        return brand

    def set_active_button(self, active_key):

        for key, button in self.menu_buttons.items():

            button.setProperty(
                "active",
                key == active_key
            )

            button.style().unpolish(button)
            button.style().polish(button)
            button.update()
