from PyQt6.QtWidgets import (
    QGroupBox,
    QLabel,
    QHBoxLayout,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from backend.database.db import SessionLocal
from backend.services.visit_service import get_visit_print_data
from frontend.widgets.theme import app_palette
from frontend.windows.print_documents import DOCUMENTS, print_document


class VisitDetailsWindow(QWidget):

    """A saved visit, read-only, with the Print menu."""

    def __init__(self, visit_id):
        super().__init__()

        self.visit_id = visit_id

        self.setPalette(app_palette())
        self.resize(760, 700)

        db = SessionLocal()

        try:
            data = get_visit_print_data(db, visit_id)
        except Exception as error:
            QMessageBox.warning(self, "Visit", str(error))
            data = None
        finally:
            db.close()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 20, 20, 14)

        if data is None:
            outer.addWidget(QLabel("The visit could not be opened."))
            return

        patient = data["patient"]
        visit = data["visit"]

        self.setWindowTitle(f"Visit {data['date']} - {patient['name']}")

        title = QLabel(f"Visit on {data['date']}")
        title.setObjectName("page_title")
        outer.addWidget(title)

        who = QLabel(patient["name"])
        who.setObjectName("secondary_text")
        outer.addWidget(who)

        if data["doctor"]["name"]:
            doctor = QLabel(data["doctor"]["name"])
            doctor.setObjectName("secondary_text")
            outer.addWidget(doctor)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        body = QWidget()
        layout = QVBoxLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        for label, key in (
            ("Complaint", "complaint"), ("History", "history"),
        ):
            self._text(layout, label, visit.get(key))

        self._eye(layout, visit)

        for label, key in (
            ("Examination findings", "examination"),
            ("Diagnosis", "diagnosis"), ("Treatment", "treatment"),
        ):
            self._text(layout, label, visit.get(key))

        if data["items"]:
            self._text(
                layout, "Medicines",
                "\n".join(
                    "• " + " - ".join(
                        x for x in (i["medication"], i["dose"],
                                    i["frequency"], i["duration"],
                                    i["notes"]) if x
                    )
                    for i in data["items"]
                )
            )

        self._text(layout, "Notes", visit.get("notes"))

        if visit.get("follow_up_date"):
            self._text(
                layout, "Follow-up",
                f"{visit['follow_up_date']:%d/%m/%Y}"
            )

        layout.addStretch()

        buttons = QHBoxLayout()
        buttons.addStretch()

        print_button = QPushButton("Print ▾")
        menu = QMenu(print_button)

        for key, (text, _) in DOCUMENTS.items():
            action = menu.addAction(text)
            action.triggered.connect(
                lambda _=False, k=key: print_document(self, k, self.visit_id)
            )

        print_button.setMenu(menu)
        buttons.addWidget(print_button)

        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        buttons.addWidget(close_button)

        outer.addLayout(buttons)

    @staticmethod
    def _text(layout, label, value):

        if not str(value or "").strip():
            return

        group = QGroupBox(label)
        inner = QVBoxLayout(group)

        field = QTextEdit()
        field.setReadOnly(True)
        field.setPlainText(str(value))
        field.setFixedHeight(
            min(220, 34 + 18 * (str(value).count("\n") + 1)
                + 18 * (len(str(value)) // 90))
        )

        inner.addWidget(field)
        layout.addWidget(group)

    @staticmethod
    def _eye(layout, visit):

        keys = ("va_od", "va_os", "bcva_od", "bcva_os", "iop_od", "iop_os",
                "ref_od", "ref_os")

        if not any(visit.get(k) for k in keys):
            return

        text = "\n".join([
            f"Vision:               OD {visit.get('va_od') or '-'}    "
            f"OS {visit.get('va_os') or '-'}",
            f"Best corrected:   OD {visit.get('bcva_od') or '-'}    "
            f"OS {visit.get('bcva_os') or '-'}",
            f"Eye pressure:     OD {visit.get('iop_od') or '-'}    "
            f"OS {visit.get('iop_os') or '-'}",
            f"Refraction:         OD {visit.get('ref_od') or '-'}    "
            f"OS {visit.get('ref_os') or '-'}",
        ])

        VisitDetailsWindow._text(layout, "Eye examination", text)
