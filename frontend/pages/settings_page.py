from pathlib import Path

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLineEdit,
    QSpinBox,
    QWidget,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QMessageBox,
    QGroupBox,
    QScrollArea
)

from backend.database.db import SessionLocal
from backend.security.authorization import can
from backend.services import backup_service
from backend.services.clinic_info_service import (
    LABELS as CLINIC_LABELS,
    get_clinic_info,
    save_clinic_info
)

from frontend.preferences import (
    LANGUAGES,
    THEMES,
    get_auto_backup,
    get_language,
    get_theme,
    restart_program,
    set_auto_backup,
    set_language,
    set_theme
)

from frontend.windows.change_password_window import (
    ChangePasswordWindow
)


class _Worker(QThread):

    """Runs a slow backup/restore job without freezing the window."""

    done = pyqtSignal(object, str)

    def __init__(self, job):
        super().__init__()
        self.job = job

    def run(self):

        db = SessionLocal()

        try:
            self.done.emit(self.job(db), "")

        except Exception as error:
            self.done.emit(None, str(error) or type(error).__name__)

        finally:
            db.close()


class SettingsPage(QWidget):

    def __init__(self, user):
        super().__init__()

        self.user = user

        self.change_password_window = None

        # The page scrolls, so nothing is squeezed when the window is small
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        outer.addWidget(scroll)

        body = QWidget()
        scroll.setWidget(body)

        layout = QVBoxLayout(body)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(12)

        title = QLabel("Settings")
        title.setObjectName("page_title")
        layout.addWidget(title)

        # ----------------------------------
        # Account: every signed-in user
        # ----------------------------------

        account = QGroupBox("My account")

        account_layout = QVBoxLayout(account)

        who = QLabel(f"Signed in as {user.username} ({user.role})")
        who.setObjectName("secondary_text")
        account_layout.addWidget(who)

        self.change_password_button = QPushButton("Change My Password")
        self.change_password_button.clicked.connect(
            self.open_change_password
        )
        account_layout.addWidget(self.change_password_button)

        layout.addWidget(account)

        # ----------------------------------
        # Appearance: every signed-in user
        # (saved on this computer, applied after a restart)
        # ----------------------------------

        appearance = QGroupBox("Appearance")

        appearance_layout = QVBoxLayout(appearance)

        language_row = QHBoxLayout()
        language_row.addWidget(QLabel("Language"))

        self.language_combo = QComboBox()

        for code, name in LANGUAGES.items():
            self.language_combo.addItem(name, code)

        self.language_combo.setCurrentIndex(
            max(0, self.language_combo.findData(get_language()))
        )

        language_row.addWidget(self.language_combo, 1)
        appearance_layout.addLayout(language_row)

        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Theme"))

        self.theme_combo = QComboBox()

        self.theme_combo.addItem("Light", "light")
        self.theme_combo.addItem("Dark", "dark")

        self.theme_combo.setCurrentIndex(
            max(0, self.theme_combo.findData(get_theme()))
        )

        theme_row.addWidget(self.theme_combo, 1)
        appearance_layout.addLayout(theme_row)

        buttons_row = QHBoxLayout()

        self.save_appearance_button = QPushButton("Save Appearance")
        self.save_appearance_button.clicked.connect(self.save_appearance)
        buttons_row.addWidget(self.save_appearance_button)

        self.restart_button = QPushButton("Restart now")
        self.restart_button.clicked.connect(restart_program)
        self.restart_button.setVisible(False)
        buttons_row.addWidget(self.restart_button)

        appearance_layout.addLayout(buttons_row)

        layout.addWidget(appearance)

        # ----------------------------------
        # Clinic details printed on documents
        # ----------------------------------

        if can("settings.clinic"):

            clinic = QGroupBox("Clinic details (printed on documents)")

            clinic_layout = QVBoxLayout(clinic)

            note = QLabel(
                "These appear at the top of prescriptions, reports, "
                "receipts and invoices. Leave the phone empty if you do "
                "not want it printed."
            )
            note.setObjectName("secondary_text")
            note.setWordWrap(True)
            clinic_layout.addWidget(note)

            self.clinic_inputs = {}

            db = SessionLocal()

            try:
                current = get_clinic_info(db)
            finally:
                db.close()

            for key, label in CLINIC_LABELS.items():

                row = QHBoxLayout()
                caption = QLabel(label)
                caption.setMinimumWidth(190)
                row.addWidget(caption)

                field = QLineEdit(current.get(key, ""))
                field.setMaxLength(200)

                # Arabic fields align right, the others left
                if key.endswith("_ar"):
                    field.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                else:
                    field.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

                self.clinic_inputs[key] = field
                row.addWidget(field, 1)
                clinic_layout.addLayout(row)

            save_clinic = QPushButton("Save Clinic Details")
            save_clinic.clicked.connect(self.save_clinic_details)
            clinic_layout.addWidget(save_clinic)

            layout.addWidget(clinic)

        # ----------------------------------
        # Database: only roles that may
        # ----------------------------------

        if can("settings.backup", "settings.restore"):

            database = QGroupBox("Database")

            database_layout = QVBoxLayout(database)

            self.db_buttons = []
            self.worker = None

            self.db_status = QLabel("")
            self.db_status.setObjectName("secondary_text")
            self.db_status.setWordWrap(True)

            if can("settings.backup"):

                backup_button = QPushButton("Backup Database")
                backup_button.clicked.connect(self.backup_database)
                database_layout.addWidget(backup_button)
                self.db_buttons.append(backup_button)

            if can("settings.restore"):

                restore_button = QPushButton("Restore Database")
                restore_button.clicked.connect(self.restore_database)
                database_layout.addWidget(restore_button)
                self.db_buttons.append(restore_button)

            if can("settings.backup"):

                enabled, folder, keep = get_auto_backup()

                self.auto_check = QCheckBox(
                    "Back up automatically when the program closes"
                )
                self.auto_check.setChecked(enabled)
                database_layout.addWidget(self.auto_check)

                folder_row = QHBoxLayout()

                self.auto_folder = QLineEdit(
                    folder or str(backup_service.default_backup_dir())
                )
                self.auto_folder.setReadOnly(True)
                # file paths always read left-to-right, even in Arabic
                self.auto_folder.setLayoutDirection(
                    Qt.LayoutDirection.LeftToRight
                )
                folder_row.addWidget(self.auto_folder, 1)

                browse = QPushButton("Choose Folder")
                browse.clicked.connect(self.choose_auto_folder)
                folder_row.addWidget(browse)

                database_layout.addLayout(folder_row)

                keep_row = QHBoxLayout()
                keep_row.addWidget(QLabel("Keep the last"))

                self.auto_keep = QSpinBox()
                self.auto_keep.setRange(1, 365)
                self.auto_keep.setValue(keep)
                keep_row.addWidget(self.auto_keep)

                keep_row.addWidget(QLabel("automatic backups"))
                keep_row.addStretch()

                database_layout.addLayout(keep_row)

                save_auto = QPushButton("Save Automatic Backup Settings")
                save_auto.clicked.connect(self.save_auto_backup)
                database_layout.addWidget(save_auto)

            database_layout.addWidget(self.db_status)

            layout.addWidget(database)

        layout.addStretch()

    def save_clinic_details(self):

        db = SessionLocal()

        try:

            save_clinic_info(
                db,
                {k: f.text() for k, f in self.clinic_inputs.items()}
            )

            QMessageBox.information(
                self, "Clinic details", "Clinic details saved."
            )

        except Exception as error:

            QMessageBox.warning(self, "Clinic details", str(error))

        finally:
            db.close()

    def save_appearance(self):

        set_language(self.language_combo.currentData())
        set_theme(self.theme_combo.currentData())

        self.restart_button.setVisible(True)

        QMessageBox.information(
            self,
            "Restart Required",
            "Appearance saved. Restart the program to apply it."
        )

    def open_change_password(self):

        self.change_password_window = ChangePasswordWindow(self.user)

        self.change_password_window.show()

    # ---------------- database backup / restore ----------------

    def _run_job(self, job, working_text, on_done):

        for button in self.db_buttons:
            button.setEnabled(False)

        self.db_status.setText(working_text)

        self.worker = _Worker(job)

        def finished(result, error):

            for button in self.db_buttons:
                button.setEnabled(True)

            self.db_status.setText("")

            on_done(result, error)

        self.worker.done.connect(finished)
        self.worker.start()

    def backup_database(self):

        start = str(
            Path(self.auto_folder.text()
                 if hasattr(self, "auto_folder")
                 else backup_service.default_backup_dir())
            / backup_service.suggested_file_name()
        )

        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Backup Database",
            start,
            "Backup files (*.backup)"
        )

        if not file_path:
            return

        def done(result, error):

            if error:
                QMessageBox.critical(self, "Backup Failed", error)
                return

            QMessageBox.information(
                self,
                "Backup Complete",
                f"The backup was saved to:\n{result}"
            )

        self._run_job(
            lambda db: backup_service.create_backup(db, file_path),
            "Backing up the database...",
            done
        )

    def restore_database(self):

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Restore Database",
            str(backup_service.default_backup_dir()),
            "Backup files (*.backup)"
        )

        if not file_path:
            return

        answer = QMessageBox.warning(
            self,
            "Restore Database",
            "Restoring will REPLACE all current data (patients, visits, "
            "invoices, users, everything) with the contents of:\n\n"
            f"{file_path}\n\n"
            "A safety copy of the current data is made first.\n\n"
            "Continue?",
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )

        if answer != QMessageBox.StandardButton.Yes:
            return

        def done(result, error):

            if error:
                QMessageBox.critical(
                    self,
                    "Restore Failed",
                    error + "\n\nYour current data was not changed."
                )
                return

            QMessageBox.information(
                self,
                "Restore Complete",
                "The data was restored. The program will now restart.\n\n"
                f"Safety copy of the previous data:\n{result}"
            )

            restart_program()

        self._run_job(
            lambda db: backup_service.restore_backup(db, file_path),
            "Restoring the database... please wait.",
            done
        )

    def choose_auto_folder(self):

        folder = QFileDialog.getExistingDirectory(
            self, "Choose Folder", self.auto_folder.text()
        )

        if folder:
            self.auto_folder.setText(folder)

    def save_auto_backup(self):

        set_auto_backup(
            self.auto_check.isChecked(),
            self.auto_folder.text(),
            self.auto_keep.value()
        )

        QMessageBox.information(
            self,
            "Saved",
            "Automatic backup settings saved."
        )
