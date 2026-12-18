"""Upload widget with drag-and-drop and file dialog support."""

from pathlib import Path
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QFileDialog,
    QMessageBox,
)

from ink2excel.core.image_loader import (
    validate_image,
    ImageMetadata,
    ImageValidationError,
    SUPPORTED_EXTENSIONS,
)
from ink2excel.utils.paths import get_user_documents_dir


class UploadDropArea(QFrame):
    """Interactive drag-and-drop frame for image selection."""

    image_dropped = Signal(Path)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self._is_drag_hovered = False
        self._setup_style()

    def _setup_style(self) -> None:
        if self._is_drag_hovered:
            self.setStyleSheet("""
                QFrame {
                    background-color: #e8f0fe;
                    border: 2px dashed #1a73e8;
                    border-radius: 12px;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame {
                    background-color: #ffffff;
                    border: 2px dashed #b0c4de;
                    border-radius: 12px;
                }
                QFrame:hover {
                    border-color: #1a73e8;
                    background-color: #f8fbff;
                }
            """)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                path = Path(urls[0].toLocalFile())
                if path.suffix.lower() in SUPPORTED_EXTENSIONS or not path.suffix:
                    event.acceptProposedAction()
                    self._is_drag_hovered = True
                    self._setup_style()
                    return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._is_drag_hovered = False
        self._setup_style()
        event.accept()

    def dropEvent(self, event) -> None:
        self._is_drag_hovered = False
        self._setup_style()
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                local_path = Path(urls[0].toLocalFile())
                event.acceptProposedAction()
                self.image_dropped.emit(local_path)
                return
        event.ignore()


class UploadWidget(QWidget):
    """Main upload screen widget containing drop area, file picker, and instructions."""

    image_selected = Signal(Path, ImageMetadata)
    error_occurred = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 24, 36, 24)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Drop Zone Frame
        self.drop_area = UploadDropArea(self)
        self.drop_area.setObjectName("UploadDropZone")
        self.drop_area.setMinimumWidth(640)
        self.drop_area.setMinimumHeight(340)
        self.drop_area.image_dropped.connect(self.process_selected_file)

        drop_layout = QVBoxLayout(self.drop_area)
        drop_layout.setContentsMargins(32, 32, 32, 32)
        drop_layout.setSpacing(12)
        drop_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Upload Graphic
        icon_label = QLabel("📥")
        icon_label.setStyleSheet("font-size: 52px; margin-bottom: 4px;")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(icon_label)

        # Primary Title
        upload_title = QLabel("Drag & Drop your handwritten table image here")
        upload_title.setStyleSheet("font-size: 19px; font-weight: 600; color: #202124;")
        upload_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(upload_title)

        # Subtitle
        upload_subtitle = QLabel("or choose a photo from your computer")
        upload_subtitle.setStyleSheet("font-size: 14px; color: #5f6368;")
        upload_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(upload_subtitle)

        # File Select Button
        self.select_button = QPushButton("Select Image")
        self.select_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.select_button.setFixedWidth(160)
        self.select_button.setStyleSheet("""
            QPushButton {
                background-color: #1a73e8;
                color: #ffffff;
                font-size: 14px;
                font-weight: 600;
                padding: 10px 20px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #1557b0;
            }
            QPushButton:pressed {
                background-color: #0d47a1;
            }
        """)
        self.select_button.clicked.connect(self.open_file_dialog)
        drop_layout.addSpacing(6)
        drop_layout.addWidget(self.select_button, alignment=Qt.AlignmentFlag.AlignCenter)

        # Supported Formats Info
        formats_label = QLabel("Supported formats: JPG, JPEG, PNG")
        formats_label.setStyleSheet("font-size: 12px; color: #80868b; margin-top: 6px;")
        formats_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(formats_label)

        layout.addWidget(self.drop_area)

    def open_file_dialog(self) -> None:
        """Open native file dialog to choose an image."""
        start_dir = str(get_user_documents_dir())
        file_path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Select Handwritten Table Image",
            start_dir,
            "Image Files (*.jpg *.jpeg *.png);;JPEG Images (*.jpg *.jpeg);;PNG Images (*.png);;All Files (*)",
        )
        if file_path_str:
            self.process_selected_file(Path(file_path_str))

    def process_selected_file(self, path: Path) -> None:
        """Validate the selected image and emit signal or display friendly error."""
        try:
            metadata = validate_image(path)
            self.image_selected.emit(path, metadata)
        except ImageValidationError as err:
            self._show_error_dialog("Image Validation Error", str(err))
            self.error_occurred.emit(str(err))
        except FileNotFoundError as err:
            self._show_error_dialog("File Not Found", str(err))
            self.error_occurred.emit(str(err))
        except Exception as err:
            msg = f"An unexpected problem occurred while reading the image:\n\n{err}"
            self._show_error_dialog("Unable to Open Image", msg)
            self.error_occurred.emit(msg)

    def _show_error_dialog(self, title: str, message: str) -> None:
        """Display an accessible, non-technical error dialog."""
        msg_box = QMessageBox(self)
        msg_box.setIcon(QMessageBox.Icon.Warning)
        msg_box.setWindowTitle(title)
        msg_box.setText(message)
        msg_box.setStandardButtons(QMessageBox.StandardButton.Ok)
        msg_box.exec()
