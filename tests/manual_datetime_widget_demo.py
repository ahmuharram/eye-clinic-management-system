import sys

from PyQt6.QtWidgets import (
    QApplication,
    QWidget,
    QVBoxLayout,
    QDateTimeEdit
)

app = QApplication(sys.argv)

window = QWidget()
layout = QVBoxLayout(window)

dt = QDateTimeEdit()

layout.addWidget(dt)

window.show()

sys.exit(app.exec())