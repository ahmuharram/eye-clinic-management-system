"""
Widgets shared by the Add Patient and Patient Details windows:

  DateOfBirthEdit  - a date that can also be "not set", with the age
                     shown next to it.
  MedicalFieldsBox - weight, height, BMI, blood type, allergies,
                     chronic conditions, medications, emergency contact.
"""

from datetime import date

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDoubleSpinBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget
)

from backend.services.patient_service import BLOOD_TYPES, age_text

from frontend.i18n import translate as tr


MIN_DATE = QDate(1900, 1, 1)

# Heights of the input controls, so nothing is squeezed together
CONTROL_HEIGHT = 38
TEXT_HEIGHT = 74


def field_block(label_text, widget, hint=None):

    """A label above a widget, with even spacing. Returns a layout."""

    block = QVBoxLayout()
    block.setSpacing(5)
    block.setContentsMargins(0, 0, 0, 0)

    label = QLabel(label_text)
    block.addWidget(label)
    block.addWidget(widget)

    return block


class OptionalDateEdit(QWidget):

    """A date that may be left empty ("Not set") with a Clear button."""

    def __init__(self, allow_future=False):
        super().__init__()

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("dd/MM/yyyy")
        self.date_edit.setMinimumDate(MIN_DATE)
        self.date_edit.setMaximumDate(
            QDate.currentDate().addYears(5)
            if allow_future else QDate.currentDate()
        )
        self.date_edit.setSpecialValueText(tr("Not set"))
        self.date_edit.setDate(MIN_DATE)
        self.date_edit.dateChanged.connect(self._changed)
        layout.addWidget(self.date_edit, 1)

        self.clear_button = QPushButton("Clear")
        self.clear_button.setToolTip("Remove the date")
        self.clear_button.clicked.connect(self.clear)
        layout.addWidget(self.clear_button)

    def clear(self):

        self.date_edit.setDate(MIN_DATE)

    def set_value(self, value):

        """value: a datetime.date or None."""

        if value:
            self.date_edit.setDate(
                QDate(value.year, value.month, value.day)
            )
        else:
            self.clear()

        self._changed()

    def value(self):

        """The date as datetime.date, or None when it is not set."""

        qdate = self.date_edit.date()

        if qdate == MIN_DATE:
            return None

        return qdate.toPyDate()

    def set_read_only(self, read_only):

        self.date_edit.setEnabled(not read_only)
        self.clear_button.setVisible(not read_only)

    def _changed(self, *_):
        pass


class DateOfBirthEdit(OptionalDateEdit):

    """Date of birth, with the age shown next to it."""

    def __init__(self):
        super().__init__()

        self.age_label = QLabel("")
        self.age_label.setObjectName("secondary_text")
        self.layout().addWidget(self.age_label)

    def _changed(self, *_):

        text = age_text(self.value())

        # "Age: 34 years" -> translated as a whole by the Arabic layer
        self.age_label.setText(f"Age: {text}" if text else "")


class MedicalFieldsBox(QGroupBox):

    """Optional medical details of a patient."""

    def __init__(self):
        super().__init__("Medical Information")

        grid = QGridLayout(self)
        grid.setContentsMargins(14, 22, 14, 14)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)

        self.weight_input = self._measure(" kg")
        grid.addLayout(field_block("Weight", self.weight_input), 0, 0)

        self.height_input = self._measure(" cm")
        grid.addLayout(field_block("Height", self.height_input), 0, 1)

        self.blood_type_combo = QComboBox()
        self.blood_type_combo.addItems([""] + BLOOD_TYPES)
        self.blood_type_combo.setMinimumHeight(CONTROL_HEIGHT)
        grid.addLayout(
            field_block("Blood Type", self.blood_type_combo), 1, 0
        )

        self.bmi_label = QLabel("BMI: -")
        self.bmi_label.setObjectName("secondary_text")
        self.bmi_label.setMinimumHeight(CONTROL_HEIGHT)
        grid.addLayout(
            field_block("Body Mass Index", self.bmi_label), 1, 1
        )

        self.allergies_input = self._text(
            "For example: penicillin, peanuts"
        )
        grid.addLayout(
            field_block("Allergies", self.allergies_input), 2, 0, 1, 2
        )

        self.conditions_input = self._text(
            "For example: diabetes, hypertension"
        )
        grid.addLayout(
            field_block("Chronic Conditions", self.conditions_input),
            3, 0, 1, 2
        )

        self.medications_input = self._text(
            "Medicines the patient takes regularly"
        )
        grid.addLayout(
            field_block("Current Medications", self.medications_input),
            4, 0, 1, 2
        )

        self.emergency_name_input = QLineEdit()
        grid.addLayout(
            field_block(
                "Emergency Contact Name", self.emergency_name_input
            ),
            5, 0
        )

        self.emergency_phone_input = QLineEdit()
        self.emergency_phone_input.setMaxLength(15)
        grid.addLayout(
            field_block(
                "Emergency Contact Phone", self.emergency_phone_input
            ),
            5, 1
        )

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)

        self.weight_input.valueChanged.connect(self._update_bmi)
        self.height_input.valueChanged.connect(self._update_bmi)

    # ------------------------------------------------------------
    # Building helpers
    # ------------------------------------------------------------

    @staticmethod
    def _measure(unit):

        box = QDoubleSpinBox()
        box.setDecimals(1)
        box.setRange(0, 500)
        box.setSuffix(tr(unit))
        box.setSpecialValueText(tr("Not set"))
        box.setValue(0)
        box.setMinimumHeight(CONTROL_HEIGHT)

        return box

    @staticmethod
    def _text(placeholder):

        edit = QTextEdit()
        edit.setPlaceholderText(placeholder)
        edit.setFixedHeight(TEXT_HEIGHT)
        edit.setTabChangesFocus(True)

        return edit

    # ------------------------------------------------------------
    # BMI
    # ------------------------------------------------------------

    def _update_bmi(self, *_):

        weight = self.weight_input.value()
        height = self.height_input.value()

        if weight <= 0 or height <= 0:
            self.bmi_label.setText("BMI: -")
            return

        bmi = weight / ((height / 100) ** 2)

        if bmi < 18.5:
            category = "Underweight"
        elif bmi < 25:
            category = "Normal weight"
        elif bmi < 30:
            category = "Overweight"
        else:
            category = "Obese"

        self.bmi_label.setText(f"BMI: {bmi:.1f} ({category})")

    # ------------------------------------------------------------
    # Reading and writing
    # ------------------------------------------------------------

    def load(self, patient):

        """Fill the fields from a Patient (missing values stay empty)."""

        def number(name):

            value = getattr(patient, name, None)

            return float(value) if value is not None else 0.0

        self.weight_input.setValue(number("weight_kg"))
        self.height_input.setValue(number("height_cm"))

        index = self.blood_type_combo.findText(
            getattr(patient, "blood_type", None) or ""
        )
        self.blood_type_combo.setCurrentIndex(max(index, 0))

        self.allergies_input.setPlainText(
            getattr(patient, "allergies", None) or ""
        )
        self.conditions_input.setPlainText(
            getattr(patient, "chronic_conditions", None) or ""
        )
        self.medications_input.setPlainText(
            getattr(patient, "current_medications", None) or ""
        )
        self.emergency_name_input.setText(
            getattr(patient, "emergency_contact_name", None) or ""
        )
        self.emergency_phone_input.setText(
            getattr(patient, "emergency_contact_phone", None) or ""
        )

        self._update_bmi()

    def values(self):

        """The fields as a dict for create_patient / update_patient."""

        weight = self.weight_input.value()
        height = self.height_input.value()

        return {
            "weight_kg": weight if weight > 0 else None,
            "height_cm": height if height > 0 else None,
            "blood_type": self.blood_type_combo.currentText(),
            "allergies": self.allergies_input.toPlainText(),
            "chronic_conditions": self.conditions_input.toPlainText(),
            "current_medications": self.medications_input.toPlainText(),
            "emergency_contact_name": self.emergency_name_input.text(),
            "emergency_contact_phone": self.emergency_phone_input.text(),
        }

    def set_read_only(self, read_only):

        for spin in (self.weight_input, self.height_input):
            spin.setReadOnly(read_only)
            spin.setButtonSymbols(
                spin.ButtonSymbols.NoButtons
                if read_only else spin.ButtonSymbols.UpDownArrows
            )

        self.blood_type_combo.setEnabled(not read_only)

        for edit in (
            self.allergies_input,
            self.conditions_input,
            self.medications_input,
            self.emergency_name_input,
            self.emergency_phone_input,
        ):
            edit.setReadOnly(read_only)