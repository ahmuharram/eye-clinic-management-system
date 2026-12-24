from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QVBoxLayout,
)

KIND_OPERATION = "operation"
KIND_EXAM = "exam"
KIND_USED_FOR = "used_for"

EYES = (("", "-"), ("R", "Right eye"), ("L", "Left eye"), ("B", "Both eyes"))


class LineDetailsDialog(QDialog):

    """
    Says who did one line of the invoice, on which eye, and whether it is
    an exam or an operation. A material from stock can instead be linked to
    the procedure it was used for.

    doctors:     [(id, name)]
    procedures:  [(line id, description)] other lines of the same invoice
    current:     the details the line has now (or None)
    result:      {"doctor_id", "eye", "kind", "for_item_id"} after OK
    """

    def __init__(self, parent, description, doctors, procedures,
                 current=None, default_used_for=False):
        super().__init__(parent)

        self.setWindowTitle("Line Details")
        self.setMinimumWidth(440)

        self.result_values = None

        current = current or {}

        layout = QVBoxLayout(self)

        title = QLabel(description)
        title.setObjectName("page_title")
        title.setWordWrap(True)
        layout.addWidget(title)

        form = QFormLayout()

        self.kind_combo = QComboBox()
        self.kind_combo.addItem("Operation / procedure", KIND_OPERATION)
        self.kind_combo.addItem("Exam (consultation)", KIND_EXAM)

        if procedures:
            self.kind_combo.addItem("Material used for a procedure",
                                    KIND_USED_FOR)

        form.addRow("This line is", self.kind_combo)

        self.doctor_combo = QComboBox()
        self.doctor_combo.addItem("- nobody -", None)

        for doctor_id, name in doctors:
            self.doctor_combo.addItem(name, doctor_id)

        self.doctor_label = QLabel("Doctor")
        form.addRow(self.doctor_label, self.doctor_combo)

        self.eye_combo = QComboBox()

        for code, name in EYES:
            self.eye_combo.addItem(name, code)

        self.eye_label = QLabel("Eye")
        form.addRow(self.eye_label, self.eye_combo)

        self.procedure_combo = QComboBox()

        for line_id, text in procedures:
            self.procedure_combo.addItem(text, line_id)

        self.procedure_label = QLabel("Used for")
        form.addRow(self.procedure_label, self.procedure_combo)

        layout.addLayout(form)

        self.hint = QLabel("")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("secondary_text")
        layout.addWidget(self.hint)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # start from what the line has now
        if current.get("for_item_id") or (default_used_for and procedures):
            kind = KIND_USED_FOR
        else:
            kind = current.get("kind") or KIND_OPERATION

        self._select(self.kind_combo, kind)
        self._select(self.doctor_combo, current.get("doctor_id"))
        self._select(self.eye_combo, current.get("eye") or "")
        self._select(self.procedure_combo, current.get("for_item_id"))

        self.kind_combo.currentIndexChanged.connect(self._kind_changed)
        self._kind_changed()

    @staticmethod
    def _select(combo, data):

        index = combo.findData(data)

        if index >= 0:
            combo.setCurrentIndex(index)

    def _kind_changed(self, *_):

        used_for = self.kind_combo.currentData() == KIND_USED_FOR

        for widget in (self.doctor_label, self.doctor_combo,
                       self.eye_label, self.eye_combo):
            widget.setVisible(not used_for)

        self.procedure_label.setVisible(used_for)
        self.procedure_combo.setVisible(used_for)

        self.hint.setText(
            "The cost of this material is taken off the procedure before "
            "the doctor's percentage is worked out."
            if used_for else
            "The doctor's share is worked out from the percentage or "
            "package set for them, on what was really collected."
        )

        self.adjustSize()

    def _accept(self):

        kind = self.kind_combo.currentData()

        if kind == KIND_USED_FOR:

            self.result_values = {
                "doctor_id": None, "eye": None, "kind": KIND_OPERATION,
                "for_item_id": self.procedure_combo.currentData(),
            }

        else:

            self.result_values = {
                "doctor_id": self.doctor_combo.currentData(),
                "eye": self.eye_combo.currentData() or None,
                "kind": kind,
                "for_item_id": None,
            }

        self.accept()
