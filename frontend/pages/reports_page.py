import csv
from datetime import date, datetime
from decimal import Decimal

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QDateEdit,
    QPushButton,
    QFileDialog,
    QMessageBox,
    QHeaderView
)

from backend.database.db import SessionLocal

from backend.services.report_service import (
    available_reports,
    run_report,
    REPORTS
)

from frontend.widgets.data_table import DataTable, SortableItem


class ReportsPage(QWidget):

    def __init__(self):
        super().__init__()

        self._result = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)

        title = QLabel("Reports")
        title.setObjectName("page_title")
        layout.addWidget(title)

        # ----------------------------------
        # Controls
        # ----------------------------------

        controls = QHBoxLayout()
        controls.setSpacing(8)

        self.report_combo = QComboBox()

        for key, name in available_reports():
            self.report_combo.addItem(name, key)

        self.report_combo.currentIndexChanged.connect(
            self.report_changed
        )
        controls.addWidget(self.report_combo)

        self.from_label = QLabel("From")
        controls.addWidget(self.from_label)

        today = QDate.currentDate()

        self.from_input = QDateEdit(QDate(today.year(), today.month(), 1))
        self.from_input.setCalendarPopup(True)
        self.from_input.setDisplayFormat("dd/MM/yyyy")
        controls.addWidget(self.from_input)

        self.to_label = QLabel("To")
        controls.addWidget(self.to_label)

        self.to_input = QDateEdit(today)
        self.to_input.setCalendarPopup(True)
        self.to_input.setDisplayFormat("dd/MM/yyyy")
        controls.addWidget(self.to_input)

        self.group_combo = QComboBox()
        self.group_combo.addItem("By day", "day")
        self.group_combo.addItem("By month", "month")
        controls.addWidget(self.group_combo)

        controls.addStretch()

        self.run_button = QPushButton("Run Report")
        self.run_button.clicked.connect(self.run)
        controls.addWidget(self.run_button)

        self.export_button = QPushButton("Export CSV")
        self.export_button.clicked.connect(self.export_csv)
        self.export_button.setEnabled(False)
        controls.addWidget(self.export_button)

        layout.addLayout(controls)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("secondary_text")
        layout.addWidget(self.summary_label)

        self.table = DataTable([])
        layout.addWidget(self.table, 1)

        if self.report_combo.count() == 0:

            self.run_button.setEnabled(False)

            self.summary_label.setText(
                "Your role has no reports available."
            )

        else:

            self.report_changed()

    # ==================================================

    def report_changed(self):

        info = REPORTS[self.report_combo.currentData()]

        for widget in (
                self.from_label, self.from_input,
                self.to_label, self.to_input):
            widget.setVisible(info["needs_dates"])

        self.group_combo.setVisible(info["needs_group"])

        self.run()

    def run(self):

        key = self.report_combo.currentData()

        if not key:
            return

        db = SessionLocal()

        try:

            result = run_report(
                db,
                key,
                self.from_input.date().toPyDate(),
                self.to_input.date().toPyDate(),
                self.group_combo.currentData()
            )

        except Exception as e:

            QMessageBox.warning(self, "Report", str(e))

            return

        finally:

            db.close()

        self._result = result

        self.show_result(result)

    @staticmethod
    def _cell(value):

        """Turn a plain value into a table cell that sorts correctly."""

        if isinstance(value, bool) or value is None:
            return "" if value is None else str(value)

        if isinstance(value, (Decimal, float)):
            return SortableItem(f"{value:.2f}", float(value))

        if isinstance(value, int):
            return SortableItem(str(value), value)

        if isinstance(value, (date, datetime)):
            return SortableItem(
                value.strftime("%d/%m/%Y"), value.toordinal()
            )

        return str(value)

    def show_result(self, result):

        columns = result["columns"]

        self.table.setColumnCount(len(columns))
        self.table.setHorizontalHeaderLabels(columns)

        header = self.table.horizontalHeader()

        header.setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )

        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setStretchLastSection(False)

        self.table.fill(
            [[self._cell(v) for v in row] for row in result["rows"]]
        )

        self.summary_label.setText(
            result["summary"] if result["rows"]
            else "No data for this period."
        )

        self.export_button.setEnabled(bool(result["rows"]))

    # ==================================================

    def export_csv(self):

        if not self._result or not self._result["rows"]:
            return

        name = self.report_combo.currentText().replace(" ", "_").lower()

        default_name = f"{name}_{date.today():%Y-%m-%d}.csv"

        filename, _ = QFileDialog.getSaveFileName(
            self, "Export Report", default_name, "CSV files (*.csv)"
        )

        if not filename:
            return

        try:

            # utf-8-sig so Excel opens Arabic and other text correctly
            with open(filename, "w", newline="", encoding="utf-8-sig") as f:

                writer = csv.writer(f)

                writer.writerow(self._result["columns"])

                for row in self._result["rows"]:

                    writer.writerow(
                        [
                            v.strftime("%d/%m/%Y")
                            if isinstance(v, (date, datetime))
                            else (f"{v:.2f}" if isinstance(v, Decimal) else v)
                            for v in row
                        ]
                    )

        except Exception as e:

            QMessageBox.critical(self, "Export", str(e))

            return

        QMessageBox.information(
            self, "Export", f"Report saved as\n{filename}"
        )

    def refresh(self):

        # The dashboard window calls this when the page is opened.
        if self.report_combo.count():
            self.run()