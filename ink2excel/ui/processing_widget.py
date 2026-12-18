"""Processing indicator widget with progress bar and stage descriptions."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QProgressBar,
    QFrame,
)


class ProcessingWidget(QWidget):
    """Clean loading screen displaying progress and reassuring the non-technical user."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 40, 40, 40)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame()
        card.setMinimumWidth(560)
        card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #dadce0;
                border-radius: 12px;
                padding: 40px;
            }
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setSpacing(18)
        card_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Graphic icon
        icon_label = QLabel("⚙️")
        icon_label.setStyleSheet("font-size: 54px; margin-bottom: 4px;")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(icon_label)

        # Title
        title = QLabel("Converting Handwritten Table...")
        title.setStyleSheet("font-size: 20px; font-weight: 700; color: #1e293b;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(title)

        # Stage status description
        self.status_label = QLabel("Analyzing image and layout...")
        self.status_label.setStyleSheet("font-size: 14px; color: #64748b; font-weight: 500;")
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self.status_label)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(10)
        self.progress_bar.setFixedHeight(12)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                background-color: #e2e8f0;
                border-radius: 6px;
                border: none;
            }
            QProgressBar::chunk {
                background-color: #1a73e8;
                border-radius: 6px;
            }
        """)
        card_layout.addWidget(self.progress_bar)

        # Offline reassurance note
        note = QLabel("🔒 100% Offline & Private • Running directly on your computer")
        note.setStyleSheet("font-size: 12px; color: #94a3b8; margin-top: 10px;")
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(note)

        layout.addWidget(card)

    def update_progress(self, percent: int, message: str) -> None:
        """Update progress bar value and status text."""
        self.progress_bar.setValue(percent)
        self.status_label.setText(message)

    def reset(self) -> None:
        """Reset progress back to initial state."""
        self.progress_bar.setValue(0)
        self.status_label.setText("Starting conversion...")
