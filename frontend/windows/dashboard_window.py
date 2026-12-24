from PyQt6.QtWidgets import (
    QWidget,
    QHBoxLayout,
    QVBoxLayout,
    QMainWindow,
    QStackedWidget
)

from PyQt6.QtGui import QGuiApplication
from backend.utils.permissions import has_permission

from frontend import live_updates
from frontend.widgets.auto_lock import AutoLock
from frontend.windows.feedback_dialog import FeedbackDialog
from frontend.widgets.sidebar import Sidebar
from frontend.widgets.topbar import TopBar

from frontend.pages.dashboard_page import DashboardPage
from frontend.pages.patients_page import PatientsPage
from frontend.pages.doctors_page import DoctorsPage
from frontend.pages.appointments_page import AppointmentsPage
from frontend.pages.accounts_page import AccountsPage
from frontend.pages.drawer_page import DrawerPage
from frontend.pages.waiting_page import WaitingPage
from frontend.pages.staff_page import StaffPage
from frontend.pages.inventory_page import InventoryPage
from frontend.pages.inventory_transactions_page import (
    InventoryTransactionsPage
)
from frontend.pages.suppliers_page import SuppliersPage
from frontend.pages.billing_page import BillingPage
from frontend.pages.reports_page import ReportsPage
from frontend.pages.users_page import UsersPage
from frontend.pages.settings_page import SettingsPage
from frontend.pages.audit_log_page import AuditLogPage


class DashboardWindow(QMainWindow):

    def __init__(self, user):
        super().__init__()

        self.user = user

        self.setWindowTitle(
            "Clinic Management System"
        )

        self.setMinimumSize(1000, 640)
        self.fit_to_screen()

        central_widget = QWidget()

        self.setCentralWidget(
            central_widget
        )

        main_layout = QHBoxLayout()

        central_widget.setLayout(
            main_layout
        )

        self.sidebar = Sidebar(
            user.role
        )

        main_layout.addWidget(
            self.sidebar
        )

        content_widget = QWidget()

        content_layout = QVBoxLayout()

        content_widget.setLayout(
            content_layout
        )

        self.topbar = TopBar(user)

        self.stack = QStackedWidget()

        content_layout.addWidget(
            self.topbar
        )

        content_layout.addWidget(
            self.stack
        )

        main_layout.addWidget(
            content_widget
        )

        self.pages = {}

        # Pages are only BUILT when the role may open them, so a page
        # never runs queries for someone without access, and start-up
        # is faster.
        self.add_page("dashboard", DashboardPage)
        self.add_page("patients", PatientsPage)
        self.add_page("doctors", DoctorsPage)
        self.add_page("appointments", AppointmentsPage)
        self.add_page("waiting", WaitingPage)
        self.add_page("staff", StaffPage)
        self.add_page("inventory", InventoryPage)
        self.add_page("transactions", InventoryTransactionsPage)
        self.add_page("suppliers", SuppliersPage)
        self.add_page("billing", BillingPage)
        self.add_page("drawer", DrawerPage)
        self.add_page("accounts", AccountsPage)
        self.add_page("reports", ReportsPage)
        self.add_page("users", UsersPage, self.user)
        self.add_page("audit", AuditLogPage)
        self.add_page("settings", SettingsPage, self.user)

        self.connect_navigation()

        self.sidebar.logout_button.clicked.connect(
            self.logout
        )

        # lock the screen after some idle minutes (or Ctrl+L)
        self.auto_lock = AutoLock(self, user)

        self.sidebar.feedback_button.clicked.connect(self.open_feedback)

        self.sidebar.lock_button.clicked.connect(self.auto_lock.lock)
        self.sidebar.autolock_button.clicked.connect(
            self.auto_lock.ask_minutes
        )

        # Open dashboard by default
        if "dashboard" in self.pages:
            self.show_page("dashboard")

    def open_feedback(self):

        FeedbackDialog(self).exec()

    def closeEvent(self, event):

        self.auto_lock.stop()

        super().closeEvent(event)

    def logout(self):

        # Imported here to avoid a circular import with login_window
        from backend.database.db import SessionLocal
        from backend.services.auth_service import logout_user
        from frontend.windows.login_window import LoginWindow

        db = SessionLocal()

        try:
            logout_user(db)

        finally:
            db.close()

        self.login_window = LoginWindow()
        self.login_window.show()

        self.close()

    def fit_to_screen(self):

        """About 80% of the screen, centred (never bigger than the screen)."""

        screen = self.screen() or QGuiApplication.primaryScreen()

        area = screen.availableGeometry()

        width = min(1400, int(area.width() * 0.8))
        height = min(900, int(area.height() * 0.8))

        self.resize(max(width, 1000), max(height, 640))

        self.move(
            area.x() + (area.width() - self.width()) // 2,
            area.y() + (area.height() - self.height()) // 2
        )

    def add_page(
            self,
            permission,
            page_class,
            *args
    ):

        if not has_permission(
                self.user.role,
                permission
        ):
            return

        widget = page_class(*args)

        self.pages[permission] = widget

        # refresh by itself when another computer changes its data
        live_updates.attach(widget, permission)

        self.stack.addWidget(widget)

    def connect_navigation(self):

        for key in self.pages.keys():

            button = (
                self.sidebar
                .menu_buttons
                .get(key)
            )

            if button:

                button.clicked.connect(
                    lambda checked=False,
                    k=key: self.show_page(k)
                )

    def show_page(
            self,
            key
    ):

        page = self.pages.get(key)

        if not page:
            return

        # Refresh the page if it supports refreshing
        if hasattr(page, "refresh"):
            page.refresh()

        self.sidebar.set_active_button(
            key
        )

        self.stack.setCurrentWidget(
            page
        )