"""
Live screens: when another computer saves something, the screens that
show it refresh by themselves.

    hub().start()            once, in main.py (PostgreSQL only)
    attach(page, "patients") in the main window, for every page

A background thread listens to PostgreSQL's notifications (see
backend/database/live_updates.py). If the connection drops it keeps
trying to reconnect and, once back, refreshes everything.
"""

import logging
import select
import time

from PyQt6.QtCore import QEvent, QObject, QThread, QTimer, pyqtSignal

from backend.database import db as database
from backend.database.live_updates import CHANNEL, INSTANCE_ID

from frontend.widgets.data_table import DataTable

logger = logging.getLogger(__name__)

ALL = "*"

# page key -> (tables it shows, name of the method that reloads it)
PAGE_RULES = {
    "dashboard": (
        {"patients", "doctors", "appointments", "billing", "payments",
         "inventory_items", "inventory_batches", "visits", "waiting_room"},
        "refresh"
    ),
    "patients": (
        {"patients", "visits", "appointments", "patient_archive"},
        "search_patient"
    ),
    "doctors": (
        {"doctors", "doctor_schedules", "doctor_time_off"},
        "search_doctor"
    ),
    "appointments": (
        {"appointments", "patients", "doctors", "doctor_schedules",
         "doctor_time_off"},
        "reload_all"
    ),
    "waiting": (
        {"waiting_room", "patients", "doctors", "appointments"},
        "refresh"
    ),
    "inventory": (
        {"inventory_items", "inventory_categories", "inventory_batches"},
        "refresh"
    ),
    "transactions": ({"inventory_transactions"}, "load_transactions"),
    "suppliers": ({"suppliers"}, "load_suppliers"),
    "billing": (
        {"billing", "billing_items", "payments", "invoice_line_details"},
        "load_invoices"
    ),
    "accounts": (
        {"payments", "expenses", "employees", "salary_payments", "attendance",
         "doctor_payouts", "billing", "billing_items", "claims",
         "invoice_contracts", "claim_payments", "contracts"},
        "refresh"
    ),
    "drawer": (
        {"payments", "doctor_payouts", "doctor_adjustments", "handovers",
         "invoice_line_details", "doctor_rates", "billing_items"},
        "refresh"
    ),
    "users": ({"users"}, "load_users"),
    "audit": ({"audit_log"}, "refresh"),
}

POLL_MS = 60_000
DEBOUNCE_MS = 500


class _Listener(QThread):

    changed = pyqtSignal(object)
    connection = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):

        import psycopg2

        url = database.engine.url

        first = True

        while not self._stop:

            conn = None

            try:

                conn = psycopg2.connect(
                    host=url.host,
                    port=url.port,
                    user=url.username,
                    password=url.password,
                    dbname=url.database,
                    connect_timeout=5,
                    keepalives=1,
                    keepalives_idle=30,
                    keepalives_interval=10,
                    keepalives_count=3,
                    application_name="eyeclinic-listener",
                    **({"sslmode": url.query["sslmode"]}
                       if "sslmode" in url.query else {})
                )

                conn.autocommit = True

                conn.cursor().execute(f"LISTEN {CHANNEL}")

                self.connection.emit(True)

                # We may have missed changes while disconnected
                if not first:
                    self.changed.emit({ALL})

                first = False

                self._listen(conn)

            except Exception:

                logger.warning("Live updates: connection lost",
                               exc_info=True)

            finally:

                self.connection.emit(False)

                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass

            # wait a little before trying again
            for _ in range(30):
                if self._stop:
                    return
                time.sleep(0.1)

    def _listen(self, conn):

        while not self._stop:

            ready = select.select([conn], [], [], 1.0)[0]

            if not ready:
                continue

            conn.poll()

            tables = set()

            while conn.notifies:

                notify = conn.notifies.pop(0)

                sender, _, names = notify.payload.partition("|")

                # our own changes are already on our own screen
                if sender != INSTANCE_ID:
                    tables.update(n for n in names.split(",") if n)

            if tables:
                self.changed.emit(tables)


class LiveUpdates(QObject):

    tables_changed = pyqtSignal(object)
    connection_changed = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self.connected = False
        self._listener = None

    def start(self):

        if self._listener is not None:
            return

        if database.engine.dialect.name != "postgresql":
            return

        self._listener = _Listener()
        self._listener.changed.connect(self.tables_changed)
        self._listener.connection.connect(self._set_connected)
        self._listener.start()

    def _set_connected(self, state):

        self.connected = state
        self.connection_changed.emit(state)

    def stop(self):

        if self._listener is not None:
            self._listener.stop()
            self._listener.wait(3000)
            self._listener = None


_hub = None


def hub():

    global _hub

    if _hub is None:
        _hub = LiveUpdates()

    return _hub


class PageRefresher(QObject):

    """Reloads one page when the tables it shows change somewhere else."""

    def __init__(self, page, tables, method):

        super().__init__(page)

        self.page = page
        self.tables = set(tables)
        self.method = method
        self.dirty = False

        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.setInterval(DEBOUNCE_MS)
        self.debounce.timeout.connect(self._maybe_reload)

        # Safety net in case a notification is ever lost
        self.poll = QTimer(self)
        self.poll.setInterval(POLL_MS)
        self.poll.timeout.connect(self._poll)
        self.poll.start()

        hub().tables_changed.connect(self._changed)

        # reload a page that changed while it was hidden when it is shown
        page.installEventFilter(self)

    def _changed(self, tables):

        if ALL in tables or self.tables & set(tables):
            self.dirty = True
            self.debounce.start()

    def _maybe_reload(self):

        if self.dirty and self.page.isVisible():
            self.reload()

    def _poll(self):

        # only when the database is reachable, so a network problem
        # does not fill the screen with error boxes
        if self.page.isVisible() and hub().connected:
            self.reload()

    def eventFilter(self, obj, event):

        if obj is self.page and event.type() == QEvent.Type.Show:

            if self.dirty:
                QTimer.singleShot(0, self.reload)

        return False

    def reload(self):

        self.dirty = False

        reload_page = getattr(self.page, self.method, None)

        if reload_page is None:
            return

        tables = self.page.findChildren(DataTable)

        kept = [
            (t, t.selected_text(0), t.verticalScrollBar().value())
            for t in tables
        ]

        try:
            reload_page()

        except Exception:
            logger.warning("Live refresh of %s failed", self.method,
                           exc_info=True)

        for table, text, scroll in kept:

            if text is not None:

                for row in range(table.rowCount()):

                    item = table.item(row, 0)

                    if item is not None and item.text() == text:
                        table.setCurrentCell(row, 0)
                        break

            table.verticalScrollBar().setValue(scroll)


def attach(page, key):

    """Make a page refresh itself when others change its data."""

    rule = PAGE_RULES.get(key)

    if rule is None:
        return None

    tables, method = rule

    if not hasattr(page, method):
        return None

    return PageRefresher(page, tables, method)
