"""Preview widget with interactive preprocessing inspector for development and review."""

from pathlib import Path
import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap, QImage, QImageReader
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QFrame,
    QFileDialog,
    QMessageBox,
    QButtonGroup,
)

from ink2excel.core.image_loader import (
    ImageMetadata,
    validate_image,
    ImageValidationError,
)
from ink2excel.core.preprocessing import (
    preprocess_image,
    create_inspection_montage,
    PreprocessingResult,
)
from ink2excel.utils.paths import get_user_documents_dir


def numpy_to_pixmap(array: np.ndarray) -> QPixmap:
    """Convert a numpy RGB or grayscale image array into a PySide6 QPixmap."""
    if array.ndim == 2:
        h, w = array.shape
        # Ensure array is contiguous uint8
        contig = np.ascontiguousarray(array, dtype=np.uint8)
        qimg = QImage(contig.data, w, h, w, QImage.Format.Format_Grayscale8)
        return QPixmap.fromImage(qimg.copy())
    elif array.ndim == 3 and array.shape[2] == 3:
        h, w, _ = array.shape
        contig = np.ascontiguousarray(array, dtype=np.uint8)
        qimg = QImage(contig.data, w, h, 3 * w, QImage.Format.Format_RGB888)
        return QPixmap.fromImage(qimg.copy())
    return QPixmap()


class ImagePreviewArea(QLabel):
    """Custom label to display scaled image preview preserving aspect ratio."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumSize(320, 240)
        self._pixmap: QPixmap | None = None
        self.setStyleSheet("background-color: #f1f3f4; border-radius: 8px;")

    def set_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self._update_display()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_display()

    def _update_display(self) -> None:
        if self._pixmap and not self._pixmap.isNull():
            target_size = self.size()
            scaled = self._pixmap.scaled(
                target_size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            super().setPixmap(scaled)
        else:
            super().setPixmap(QPixmap())


class PreviewWidget(QWidget):
    """Widget displaying uploaded image preview, preprocessing inspector, and action buttons."""

    remove_requested = Signal()
    replace_requested = Signal()
    image_changed = Signal(Path, ImageMetadata)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_path: Path | None = None
        self._current_metadata: ImageMetadata | None = None
        self._preprocessing_result: PreprocessingResult | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 16, 32, 16)
        layout.setSpacing(12)

        # 1. Main Card Container
        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #dadce0;
                border-radius: 10px;
            }
        """)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)

        # Top Bar: File Info & Action Buttons
        top_bar = QHBoxLayout()

        # File metadata info
        info_layout = QVBoxLayout()
        info_layout.setSpacing(2)
        self.filename_label = QLabel("document_image.jpg")
        self.filename_label.setStyleSheet("font-size: 16px; font-weight: 700; color: #202124;")
        self.details_label = QLabel("1920 × 1080 px • 1.2 MB • JPG")
        self.details_label.setStyleSheet("font-size: 13px; color: #5f6368;")
        info_layout.addWidget(self.filename_label)
        info_layout.addWidget(self.details_label)
        top_bar.addLayout(info_layout)

        top_bar.addStretch()

        # Replace Button
        self.replace_btn = QPushButton("Replace Image")
        self.replace_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.replace_btn.setStyleSheet("""
            QPushButton {
                background-color: #f1f3f4;
                color: #1a73e8;
                border: 1px solid #dadce0;
                border-radius: 6px;
                padding: 7px 14px;
                font-weight: 600;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #e8f0fe;
                border-color: #1a73e8;
            }
        """)
        self.replace_btn.clicked.connect(self.replace_image)
        top_bar.addWidget(self.replace_btn)

        # Remove Button
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.setStyleSheet("""
            QPushButton {
                background-color: #ffffff;
                color: #d93025;
                border: 1px solid #fce8e6;
                border-radius: 6px;
                padding: 7px 14px;
                font-weight: 600;
                font-size: 13px;
            }
            QPushButton:hover {
                background-color: #fce8e6;
                border-color: #d93025;
            }
        """)
        self.remove_btn.clicked.connect(self.remove_image)
        top_bar.addWidget(self.remove_btn)

        card_layout.addLayout(top_bar)

        # 2. View Mode Selector Bar (Inspect Preprocessing during development)
        view_bar = QHBoxLayout()
        view_bar.setSpacing(8)

        view_label = QLabel("View:")
        view_label.setStyleSheet("font-size: 12px; font-weight: 600; color: #5f6368;")
        view_bar.addWidget(view_label)

        self.btn_group = QButtonGroup(self)
        self.btn_group.setExclusive(True)

        pill_style = """
            QPushButton {
                background-color: #f1f3f4;
                color: #3c4043;
                border: 1px solid #dadce0;
                border-radius: 12px;
                padding: 4px 12px;
                font-size: 12px;
                font-weight: 500;
            }
            QPushButton:checked {
                background-color: #1a73e8;
                color: #ffffff;
                border-color: #1a73e8;
                font-weight: 600;
            }
            QPushButton:hover:!checked {
                background-color: #e8eaed;
            }
        """

        self.btn_view_orig = QPushButton("Original")
        self.btn_view_orig.setCheckable(True)
        self.btn_view_orig.setChecked(True)
        self.btn_view_orig.setStyleSheet(pill_style)
        self.btn_group.addButton(self.btn_view_orig)
        view_bar.addWidget(self.btn_view_orig)

        self.btn_view_enhanced = QPushButton("Enhanced (OCR)")
        self.btn_view_enhanced.setCheckable(True)
        self.btn_view_enhanced.setStyleSheet(pill_style)
        self.btn_group.addButton(self.btn_view_enhanced)
        view_bar.addWidget(self.btn_view_enhanced)

        self.btn_view_binary = QPushButton("Binarized (Table)")
        self.btn_view_binary.setCheckable(True)
        self.btn_view_binary.setStyleSheet(pill_style)
        self.btn_group.addButton(self.btn_view_binary)
        view_bar.addWidget(self.btn_view_binary)

        self.btn_view_montage = QPushButton("Comparison Montage")
        self.btn_view_montage.setCheckable(True)
        self.btn_view_montage.setStyleSheet(pill_style)
        self.btn_group.addButton(self.btn_view_montage)
        view_bar.addWidget(self.btn_view_montage)

        view_bar.addStretch()

        self.skew_label = QLabel("")
        self.skew_label.setStyleSheet("font-size: 12px; color: #5f6368; font-style: italic;")
        view_bar.addWidget(self.skew_label)

        self.btn_group.buttonClicked.connect(self._on_view_mode_changed)
        card_layout.addLayout(view_bar)

        # Image Viewer Area
        self.preview_area = ImagePreviewArea(self)
        card_layout.addWidget(self.preview_area, 1)

        layout.addWidget(card, 1)

    def set_image(self, path: Path, metadata: ImageMetadata) -> None:
        """Display image preview, compute preprocessing, and populate inspector."""
        self._current_path = path
        self._current_metadata = metadata

        self.filename_label.setText(metadata.filename)
        self.details_label.setText(
            f"{metadata.formatted_resolution} • {metadata.formatted_file_size} • {metadata.format}"
        )

        # Execute preprocessing pipeline
        self._preprocessing_result = preprocess_image(path)

        # Update skew info
        angle = self._preprocessing_result.deskew_angle
        if abs(angle) >= 0.5:
            self.skew_label.setText(f"Detected tilt: {angle:+.1f}° (Deskewed)")
        else:
            self.skew_label.setText("Detected tilt: 0.0° (Level)")

        # Reset view button to Original
        self.btn_view_orig.setChecked(True)
        self._display_selected_view()

    def _on_view_mode_changed(self) -> None:
        """Handle user changing preview display mode."""
        self._display_selected_view()

    def _display_selected_view(self) -> None:
        """Render the appropriate preprocessed stream."""
        if not self._preprocessing_result:
            return

        res = self._preprocessing_result
        if self.btn_view_orig.isChecked():
            pixmap = numpy_to_pixmap(res.original)
        elif self.btn_view_enhanced.isChecked():
            pixmap = numpy_to_pixmap(res.enhanced)
        elif self.btn_view_binary.isChecked():
            pixmap = numpy_to_pixmap(res.binarized)
        elif self.btn_view_montage.isChecked():
            montage = create_inspection_montage(res)
            pixmap = numpy_to_pixmap(montage)
        else:
            pixmap = numpy_to_pixmap(res.original)

        self.preview_area.set_pixmap(pixmap)

    def replace_image(self) -> None:
        """Open file dialog to replace current image."""
        start_dir = str(get_user_documents_dir())
        file_path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Replacement Image",
            start_dir,
            "Image Files (*.jpg *.jpeg *.png);;JPEG Images (*.jpg *.jpeg);;PNG Images (*.png);;All Files (*)",
        )
        if file_path_str:
            new_path = Path(file_path_str)
            try:
                new_metadata = validate_image(new_path)
                self.set_image(new_path, new_metadata)
                self.image_changed.emit(new_path, new_metadata)
            except ImageValidationError as err:
                QMessageBox.warning(self, "Invalid Replacement Image", str(err))
            except Exception as err:
                QMessageBox.warning(self, "Unable to Open Image", f"Could not load image:\n{err}")

    def remove_image(self) -> None:
        """Clear current preview and notify parent to return to upload screen."""
        self._current_path = None
        self._current_metadata = None
        self._preprocessing_result = None
        self.preview_area.set_pixmap(QPixmap())
        self.skew_label.setText("")
        self.remove_requested.emit()

    @property
    def current_image_path(self) -> Path | None:
        return self._current_path

    @property
    def current_metadata(self) -> ImageMetadata | None:
        return self._current_metadata

    @property
    def preprocessing_result(self) -> PreprocessingResult | None:
        return self._preprocessing_result
