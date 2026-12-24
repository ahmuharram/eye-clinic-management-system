from PyQt6.QtWidgets import (
    QFrame,
    QLabel,
    QVBoxLayout
)

from PyQt6.QtCore import (
    Qt,
    pyqtSignal
)


class StatCard(QFrame):

    clicked = pyqtSignal()

    def __init__(
            self,
            title,
            value,
            icon="",
            clickable=False
    ):
        super().__init__()

        self.setObjectName("stat_card")

        layout = QVBoxLayout()
        self.setLayout(layout)

        self.icon_label = QLabel(icon)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.icon_label.setObjectName("stat_icon")
        layout.addWidget(self.icon_label)

        self.value_label = QLabel(str(value))
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.value_label.setObjectName("stat_value")
        layout.addWidget(self.value_label)

        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_label.setObjectName("stat_title")
        layout.addWidget(self.title_label)

        # The hand cursor promises a click, so only show it when the
        # card really does something.
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_value(self, value):

        self.value_label.setText(str(value))

    def mousePressEvent(self, event):

        self.clicked.emit()

        super().mousePressEvent(event)