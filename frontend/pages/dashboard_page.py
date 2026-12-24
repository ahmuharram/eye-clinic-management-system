from datetime import date, datetime

from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QScrollArea,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services.dashboard_service import (
    get_dashboard_details,
    get_dashboard_statistics,
)
from frontend.widgets.data_table import DataTable, SortableItem
from frontend.widgets.stat_card import StatCard
from frontend.widgets.theme import STATUS_COLORS, WARNING, DANGER


def _coloured(text, colours):

    item = QTableWidgetItem(text)

    if colours:
        item.setBackground(QBrush(QColor(colours[0])))
        item.setForeground(QBrush(QColor(colours[1])))

    return item


class DashboardPage(QWidget):

    """
    Today at a glance: the figures, then the lists that need attention.
    Only the sections the signed-in role may see are shown.
    """

    def __init__(self):
        super().__init__()

        self.show_clinical = can("dashboard.clinical")
        self.show_finance = can("dashboard.finance")
        self.show_inventory = can("dashboard.inventory")

        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(12)

        header = QHBoxLayout()

        title = QLabel("Dashboard")
        title.setObjectName("page_title")
        header.addWidget(title)

        header.addStretch()

        self.today_label = QLabel(f"{date.today():%A, %d %B %Y}")
        self.today_label.setObjectName("secondary_text")
        header.addWidget(self.today_label)

        outer.addLayout(header)

        # ---------- figures ----------
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(12)

        self.cards = {}

        def add_card(key, label, value, icon):

            card = StatCard(label, value, icon)
            self.cards[key] = card
            cards_layout.addWidget(card)

        if self.show_clinical:
            add_card("appointments", "Today's Appointments", 0, "📅")
            add_card("waiting", "Waiting Now", 0, "🪑")
            add_card("new_patients", "New Patients This Month", 0, "🆕")
            add_card("patients", "Patients", 0, "👥")
            add_card("doctors", "Active Doctors", 0, "🩺")

        if self.show_finance:
            add_card("collected_today", "Collected Today", "0 EGP", "💰")
            add_card("unpaid", "Unpaid Bills", 0, "🧾")

        if self.show_inventory:
            add_card("low_stock", "Low Stock", 0, "📦")

        outer.addLayout(cards_layout)

        # ---------- lists (scroll if the window is small) ----------
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        body = QWidget()
        self.grid = QGridLayout(body)
        self.grid.setContentsMargins(0, 0, 8, 0)
        self.grid.setSpacing(14)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, 1)

        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self.tables = {}

        sections = []

        if self.show_clinical:
            sections.append((
                "appointments", "Today's Appointments",
                ["Time", "Patient", "Doctor", "Status"], 1))
            if can("visits.view"):
                sections.append((
                    "follow_ups", "Follow-ups Due This Week",
                    ["Date", "Patient", "Diagnosis"], 1))

        if self.show_finance:
            sections.append((
                "unpaid", "Unpaid Invoices (oldest first)",
                ["Invoice", "Patient", "Date", "Balance"], 1))

        if self.show_inventory:
            sections.append((
                "low_stock", "Low Stock",
                ["Item", "In stock", "Reorder at"], 1))
            sections.append((
                "expiring", "Expiring Within 60 Days",
                ["Item", "Expires", "Left"], 1))

        for position, (key, heading, headers, _) in enumerate(sections):

            box = QVBoxLayout()

            label = QLabel(heading)
            label.setObjectName("page_subtitle")
            font = label.font()
            font.setBold(True)
            label.setFont(font)
            box.addWidget(label)

            table = DataTable(headers)
            table.setMinimumHeight(190)
            table.setMaximumHeight(300)
            box.addWidget(table)

            self.tables[key] = table

            self.grid.addLayout(box, position // 2, position % 2)

        self.grid.setRowStretch(len(sections) // 2 + 1, 1)

        self.load_dashboard()

    # ----------------------------------------------------------

    @staticmethod
    def _fill(table, rows, empty_text):

        if not rows:
            rows = [[empty_text] + [""] * (table.columnCount() - 1)]

        table.fill(rows)

    def load_dashboard(self):

        db = SessionLocal()

        try:

            stats = get_dashboard_statistics(db)
            details = get_dashboard_details(db)

        except Exception as e:

            QMessageBox.warning(self, "Dashboard", str(e))
            return

        finally:

            db.close()

        for key, card in self.cards.items():

            value = stats.get(key, 0)

            card.set_value(
                f"{float(value):,.2f} EGP" if key == "collected_today"
                else value
            )

        t = self.tables

        if "appointments" in t:

            self._fill(t["appointments"], [
                [a["time"], a["patient"], a["doctor"],
                 _coloured(a["status"], STATUS_COLORS.get(a["status"]))]
                for a in details.get("appointments", [])
            ], "No appointments today.")

        if "follow_ups" in t:

            self._fill(t["follow_ups"], [
                [(f"{f['date']:%d/%m/%Y}", f["date"]), f["patient"],
                 f["diagnosis"]]
                for f in details.get("follow_ups", [])
            ], "No follow-ups due.")

        if "unpaid" in t:

            rows = []

            for u in details.get("unpaid", []):

                when = u["date"]

                rows.append([
                    u["number"], u["patient"],
                    (f"{when:%d/%m/%Y}" if when else "",
                     when.timestamp() if when else 0),
                    _coloured(
                        f"{u['balance']:,.2f}",
                        WARNING if u["status"] == "Partial" else None
                    ),
                ])

            self._fill(t["unpaid"], rows, "No unpaid invoices.")

        if "low_stock" in t:

            self._fill(t["low_stock"], [
                [i["name"],
                 _coloured(str(i["quantity"]),
                           DANGER if i["quantity"] <= 0 else WARNING),
                 str(i["reorder"])]
                for i in details.get("low_stock", [])
            ], "Nothing is running low.")

        if "expiring" in t:

            today = date.today()

            rows = []

            for i in details.get("expiring", []):

                expiry = i["expiry"]

                as_date = (
                    expiry.date() if isinstance(expiry, datetime) else expiry
                )

                rows.append([
                    i["name"] + (f"  ({i['batch']})" if i.get("batch") else ""),
                    _coloured(
                        f"{as_date:%d/%m/%Y}",
                        DANGER if as_date < today else WARNING),
                    str(i["quantity"]),
                ])

            self._fill(t["expiring"], rows, "Nothing is about to expire.")

    def refresh(self):

        self.load_dashboard()
