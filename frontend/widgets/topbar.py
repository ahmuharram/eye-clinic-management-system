from PyQt6.QtWidgets import (
    QWidget,
    QLabel,
    QHBoxLayout
)


class TopBar(QWidget):

    def __init__(self, user):
        super().__init__()

        layout = QHBoxLayout()

        self.setLayout(layout)

        title = QLabel("Clinic Management System")

        user_label = QLabel(
            f"{user.username} ({user.role})"
        )

        layout.addWidget(title)

        layout.addStretch()

        layout.addWidget(user_label)