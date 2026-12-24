from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from backend.utils import app_config


class ConnectionSetupDialog(QDialog):

    """
    Where is the clinic database? Shown the first time the program starts
    on a computer, and when the server cannot be reached.
    """

    def __init__(self, parent=None, message=None):
        super().__init__(parent)

        self.setWindowTitle("EyeClinic - Connect to the Clinic Database")
        self.setMinimumWidth(480)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        intro = QLabel(
            message
            or "Enter the details of the clinic's database server. "
               "Ask whoever set up the server computer if you do not "
               "know them. You only do this once on each computer."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        saved = app_config.current_settings()

        form = QFormLayout()

        self.host_input = QLineEdit(saved["host"])
        self.host_input.setPlaceholderText("Server address, e.g. 192.168.1.10")
        form.addRow("Server address", self.host_input)

        self.port_input = QLineEdit(saved["port"] or "5432")
        form.addRow("Port", self.port_input)

        self.name_input = QLineEdit(saved["name"])
        form.addRow("Database name", self.name_input)

        self.user_input = QLineEdit(saved["user"])
        form.addRow("User", self.user_input)

        self.password_input = QLineEdit(saved["password"])
        self.password_input.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Password", self.password_input)

        for field in (self.host_input, self.port_input, self.name_input,
                      self.user_input, self.password_input):
            field.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

        layout.addLayout(form)

        self.result_label = QLabel("")
        self.result_label.setWordWrap(True)
        layout.addWidget(self.result_label)

        row = QHBoxLayout()

        self.test_button = QPushButton("Test Connection")
        self.test_button.clicked.connect(self.run_test)
        row.addWidget(self.test_button)

        row.addStretch()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        row.addWidget(buttons)

        layout.addLayout(row)

    def _values(self):

        return app_config.validate(
            self.host_input.text(), self.port_input.text(),
            self.name_input.text(), self.user_input.text(),
            self.password_input.text(),
        )

    def _show(self, level, text):

        colour = {"ok": "#1e7e34", "warn": "#b36b00", "error": "#c62828"}[level]

        self.result_label.setStyleSheet(f"color: {colour};")
        self.result_label.setText(text)

    def run_test(self):

        try:
            values = self._values()
        except ValueError as error:
            self._show("error", str(error))
            return None

        self.test_button.setEnabled(False)
        self.test_button.setText("Testing...")
        self.repaint()

        try:
            level, text = app_config.test_connection(*values)
        finally:
            self.test_button.setEnabled(True)
            self.test_button.setText("Test Connection")

        self._show(level, text)

        return level

    def save(self):

        level = self.run_test()

        if level is None:
            return

        if level != "ok":

            answer = QMessageBox.question(
                self, "Save anyway?",
                "The connection test did not succeed:\n\n"
                f"{self.result_label.text()}\n\nSave these details anyway?",
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

        try:
            app_config.save_settings(*self._values())
        except (ValueError, OSError) as error:
            self._show("error", str(error))
            return

        self.accept()
