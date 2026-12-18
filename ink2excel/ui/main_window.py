"""Main Window orchestrating the complete Ink2Excel desktop application workflow."""

import sys
import subprocess
from pathlib import Path
from typing import Optional, List, TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QThread
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStatusBar,
    QFrame,
    QStackedWidget,
    QMessageBox,
)

from ink2excel.ui.upload_widget import UploadWidget
from ink2excel.ui.preview_widget import PreviewWidget
from ink2excel.ui.processing_widget import ProcessingWidget
from ink2excel.ui.review_widget import ReviewWidget
from ink2excel.core.image_loader import ImageMetadata
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.utils.paths import get_default_output_dir, get_icon_path
from ink2excel.utils.logging_config import setup_logging

if TYPE_CHECKING:
    from ink2excel.core.conversion_pipeline import ConversionWorker
    from ink2excel.export.excel_generator import ExcelGenerator

logger = setup_logging()


class MainWindow(QMainWindow):
    """Primary desktop application window for Ink2Excel."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Ink2Excel")
        self.resize(960, 680)
        self.setMinimumSize(820, 580)

        icon_p = get_icon_path()
        if icon_p:
            self.setWindowIcon(QIcon(str(icon_p)))

        self._loaded_image_path: Optional[Path] = None
        self._loaded_metadata: Optional[ImageMetadata] = None
        self._current_table: Optional[StructuredTable] = None
        self._conversion_thread: Optional[QThread] = None
        self._worker: Optional[Any] = None
        self._excel_generator: Optional[Any] = None

        self._setup_stylesheet()
        self._setup_ui()

    def _setup_stylesheet(self) -> None:
        """Apply a clean, modern, accessible light theme suitable for non-technical users."""
        self.setStyleSheet("""
            QMainWindow {
                background-color: #f5f7fa;
            }
            QWidget {
                font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, "Helvetica Neue", sans-serif;
                color: #202124;
                font-size: 14px;
            }
            /* Header */
            QFrame#HeaderCard {
                background-color: #ffffff;
                border-bottom: 1px solid #e2e8f0;
                padding: 10px 24px;
            }
            QLabel#AppTitle {
                font-size: 22px;
                font-weight: 700;
                color: #1a73e8;
            }
            QLabel#AppSubtitle {
                font-size: 13px;
                color: #5f6368;
            }
            /* Action Bar */
            QFrame#ActionBar {
                background-color: #ffffff;
                border-top: 1px solid #e2e8f0;
                padding: 12px 28px;
            }
            QLabel#StepInstruction {
                font-size: 14px;
                color: #3c4043;
                font-weight: 500;
            }
            QPushButton {
                background-color: #1a73e8;
                color: #ffffff;
                font-size: 14px;
                font-weight: 600;
                padding: 10px 24px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #1557b0;
            }
            QPushButton:pressed {
                background-color: #0d47a1;
            }
            QPushButton:disabled {
                background-color: #e0e0e0;
                color: #9e9e9e;
            }
            QPushButton#SecondaryButton {
                background-color: #ffffff;
                color: #3c4043;
                border: 1px solid #dadce0;
                font-weight: 500;
                padding: 8px 16px;
            }
            QPushButton#SecondaryButton:hover {
                background-color: #f1f3f4;
            }
            QStatusBar {
                background-color: #f8f9fa;
                border-top: 1px solid #e8eaed;
                color: #5f6368;
                font-size: 12px;
            }
        """)

    def _setup_ui(self) -> None:
        """Construct the visual hierarchy: Header, Stacked Views, and Action Bar."""
        central_widget = QWidget(self)
        self.setCentralWidget(central_widget)

        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 1. Header Area
        header_frame = QFrame()
        header_frame.setObjectName("HeaderCard")
        header_layout = QHBoxLayout(header_frame)
        header_layout.setContentsMargins(24, 14, 24, 14)

        title_vbox = QVBoxLayout()
        title_vbox.setSpacing(2)
        title_label = QLabel("Ink2Excel")
        title_label.setObjectName("AppTitle")
        subtitle_label = QLabel("Convert photographs and scans of handwritten tables into Excel spreadsheets")
        subtitle_label.setObjectName("AppSubtitle")
        title_vbox.addWidget(title_label)
        title_vbox.addWidget(subtitle_label)
        header_layout.addLayout(title_vbox)

        header_layout.addStretch()

        open_folder_btn = QPushButton("Open Saved Files Folder")
        open_folder_btn.setObjectName("SecondaryButton")
        open_folder_btn.setToolTip("Open folder where converted Excel spreadsheets are saved (Downloads)")
        open_folder_btn.clicked.connect(self._open_output_folder)
        header_layout.addWidget(open_folder_btn)

        mobile_btn = QPushButton("📱 Android / Phone Mode")
        mobile_btn.setObjectName("SecondaryButton")
        mobile_btn.setToolTip("Use Ink2Excel on your Android phone with direct camera photo clicking")
        mobile_btn.clicked.connect(self._show_mobile_dialog)
        header_layout.addWidget(mobile_btn)

        main_layout.addWidget(header_frame)

        # 2. Main Stacked Content Views
        self.stacked_widget = QStackedWidget(self)

        # Page 0: Upload View
        self.upload_widget = UploadWidget(self)
        self.upload_widget.image_selected.connect(self._on_image_selected)
        self.stacked_widget.addWidget(self.upload_widget)

        # Page 1: Preview View
        self.preview_widget = PreviewWidget(self)
        self.preview_widget.remove_requested.connect(self._on_image_removed)
        self.preview_widget.image_changed.connect(self._on_image_selected)
        self.stacked_widget.addWidget(self.preview_widget)

        # Page 2: Processing View (Progress Indicator)
        self.processing_widget = ProcessingWidget(self)
        self.stacked_widget.addWidget(self.processing_widget)

        # Page 3: Review View (Spreadsheet Review & Edit)
        self.review_widget = ReviewWidget(self)
        self.review_widget.save_requested.connect(self._on_save_excel_requested)
        self.review_widget.process_another_requested.connect(self._on_image_removed)
        self.review_widget.open_folder_requested.connect(self._open_output_folder)
        self.stacked_widget.addWidget(self.review_widget)

        main_layout.addWidget(self.stacked_widget, 1)

        # 3. Action Bar (Bottom - visible on Upload & Preview pages)
        self.action_bar = QFrame()
        self.action_bar.setObjectName("ActionBar")
        action_layout = QHBoxLayout(self.action_bar)
        action_layout.setContentsMargins(28, 12, 28, 12)

        self.step_label = QLabel("Step 1: Upload a handwritten table image to begin.")
        self.step_label.setObjectName("StepInstruction")
        action_layout.addWidget(self.step_label)

        action_layout.addStretch()

        self.convert_btn = QPushButton("Convert to Excel")
        self.convert_btn.setDisabled(True)
        self.convert_btn.setToolTip("Upload an image to enable conversion")
        self.convert_btn.clicked.connect(self._start_conversion)
        action_layout.addWidget(self.convert_btn)

        main_layout.addWidget(self.action_bar)

        # 4. Status Bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready. Application running locally and offline.")

    def _on_image_selected(self, path: Path, metadata: ImageMetadata) -> None:
        """Handle new image upload or replacement."""
        self._loaded_image_path = path
        self._loaded_metadata = metadata

        self.preview_widget.set_image(path, metadata)
        self.stacked_widget.setCurrentWidget(self.preview_widget)
        self.action_bar.show()

        self.convert_btn.setEnabled(True)
        self.convert_btn.setToolTip("Click to convert this handwritten table to Excel")
        self.step_label.setText("Step 2: Ready to convert. Click 'Convert to Excel' to process.")
        self.status_bar.showMessage(
            f"Loaded: {metadata.filename} ({metadata.formatted_resolution}, {metadata.formatted_file_size})"
        )

    def _on_image_removed(self) -> None:
        """Handle image removal and reset to upload view."""
        self._loaded_image_path = None
        self._loaded_metadata = None
        self._current_table = None

        self.stacked_widget.setCurrentWidget(self.upload_widget)
        self.action_bar.show()
        self.convert_btn.setEnabled(False)
        self.convert_btn.setToolTip("Upload an image first to enable conversion")
        self.step_label.setText("Step 1: Upload a handwritten table image to begin.")
        self.status_bar.showMessage("Ready. Application running locally and offline.")

    def _start_conversion(self) -> None:
        """Initiate background conversion worker on separate QThread to keep UI responsive."""
        if not self._loaded_image_path:
            return

        # Pre-flight check: verify offline AI model is installed
        from ink2excel.models.model_loader import ModelLoader
        loader = ModelLoader.get_instance()
        if not loader.is_model_installed():
            model_path = loader.get_local_model_path()
            QMessageBox.warning(
                self,
                "Offline AI Model Missing",
                "The offline AI handwriting model could not be found:\n\n"
                f"📁 Expected location:\n{model_path}\n\n"
                "Setup instructions:\n"
                "1. Place the 'models_data' folder in the same directory as Ink2Excel.exe,\n"
                f"   or copy it to: {model_path.parent}\n"
                "2. Ensure 'config.json' and model weight files are present.\n"
                "3. Re-launch Ink2Excel to convert.",
            )
            return

        # Switch to Processing view and hide bottom action bar
        self.processing_widget.reset()
        self.stacked_widget.setCurrentWidget(self.processing_widget)
        self.action_bar.hide()
        self.status_bar.showMessage("Converting table with local offline AI...")

        # Setup worker thread
        from ink2excel.core.conversion_pipeline import ConversionWorker
        self._conversion_thread = QThread()
        self._worker = ConversionWorker(self._loaded_image_path)
        self._worker.moveToThread(self._conversion_thread)

        self._conversion_thread.started.connect(self._worker.run)
        self._worker.progress_changed.connect(self.processing_widget.update_progress)
        self._worker.conversion_completed.connect(self._on_conversion_completed)
        self._worker.conversion_failed.connect(self._on_conversion_failed)

        # Cleanup connections
        self._worker.conversion_completed.connect(self._conversion_thread.quit)
        self._worker.conversion_failed.connect(self._conversion_thread.quit)
        self._conversion_thread.finished.connect(self._worker.deleteLater)
        self._conversion_thread.finished.connect(self._conversion_thread.deleteLater)

        self._conversion_thread.start()

    def _on_conversion_completed(self, table: StructuredTable) -> None:
        """Handle successful conversion and transition to Review view."""
        self._current_table = table
        self.review_widget.set_table(table, image_path=self._loaded_image_path)
        self.stacked_widget.setCurrentWidget(self.review_widget)
        self.action_bar.hide()

        uncertain_num = len(table.uncertain_cells)
        if uncertain_num > 0:
            msg = f"Table extracted ({table.num_rows}×{table.num_cols}). {uncertain_num} uncertain cell(s) highlighted for review."
        else:
            msg = f"Table extracted successfully ({table.num_rows}×{table.num_cols}). Ready to save."

        self.status_bar.showMessage(msg)

    def _on_conversion_failed(self, error_message: str) -> None:
        """Handle conversion failure gracefully with user-friendly alert."""
        self.stacked_widget.setCurrentWidget(self.preview_widget)
        self.action_bar.show()
        self.status_bar.showMessage("Conversion was not completed.")

        QMessageBox.warning(
            self,
            "Conversion Incomplete",
            f"Ink2Excel could not extract a table from this image:\n\n{error_message}\n\n"
            "Please check that the image is in focus and contains a legible table.",
        )

    def _on_save_excel_requested(self, edited_matrix: List[List[str]]) -> None:
        """Generate formatted Excel file from the reviewed/edited table data."""
        try:
            if self._excel_generator is None:
                from ink2excel.export.excel_generator import ExcelGenerator
                self._excel_generator = ExcelGenerator()
            base_prefix = self._loaded_image_path.stem if self._loaded_image_path else "Table"
            out_file = self._excel_generator.generate_excel(
                table_input=edited_matrix,
                base_name=base_prefix,
            )

            self.status_bar.showMessage(f"Saved: {out_file.name}")

            # Friendly success dialog
            msg_box = QMessageBox(self)
            msg_box.setIcon(QMessageBox.Icon.Information)
            msg_box.setWindowTitle("Excel File Saved Successfully")
            msg_box.setText(
                f"Your table was successfully converted and saved to:\n\n"
                f"📁 {out_file.name}\n\n"
                f"Location:\n{out_file.parent}"
            )

            btn_open_file = msg_box.addButton("Open Excel File", QMessageBox.ButtonRole.ActionRole)
            btn_open_folder = msg_box.addButton("Open Saved Folder", QMessageBox.ButtonRole.ActionRole)
            btn_done = msg_box.addButton("Done", QMessageBox.ButtonRole.AcceptRole)

            msg_box.exec()

            clicked = msg_box.clickedButton()
            if clicked == btn_open_file:
                self._open_file(out_file)
            elif clicked == btn_open_folder:
                self._open_output_folder()

        except Exception as exc:
            logger.error("Failed to save Excel file: %s", exc)
            QMessageBox.critical(
                self,
                "Unable to Save Excel File",
                f"An error occurred while saving the Excel file:\n\n{exc}",
            )

    def _open_file(self, file_path: Path) -> None:
        """Launch the generated Excel file in user's default spreadsheet app."""
        try:
            if sys.platform == "win32":
                subprocess.run(["cmd", "/c", "start", "", str(file_path)], check=False)
            elif sys.platform == "darwin":
                subprocess.run(["open", str(file_path)], check=False)
            else:
                subprocess.run(["xdg-open", str(file_path)], check=False)
        except Exception as exc:
            logger.warning("Could not launch file: %s", exc)

    def _open_output_folder(self) -> None:
        """Open the default output directory in Windows File Explorer."""
        out_dir = get_default_output_dir()
        try:
            if sys.platform == "win32":
                subprocess.run(["explorer", str(out_dir)], check=False)
            elif sys.platform == "darwin":
                subprocess.run(["open", str(out_dir)], check=False)
            else:
                subprocess.run(["xdg-open", str(out_dir)], check=False)
        except Exception as exc:
            QMessageBox.warning(
                self,
                "Unable to Open Folder",
                f"Could not open folder:\n{out_dir}\n\nError: {exc}",
            )

    def _show_mobile_dialog(self) -> None:
        """Show QR code and pairing instructions for Android phone access."""
        from ink2excel.server.mobile_server import start_mobile_server, get_local_ip
        srv, url = start_mobile_server()

        from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QHBoxLayout, QPushButton
        from PySide6.QtGui import QPixmap, QImage
        import urllib.request

        dialog = QDialog(self)
        dialog.setWindowTitle("Ink2Excel on Android")
        dialog.setMinimumWidth(440)
        dialog.setStyleSheet("background-color: #ffffff; color: #202124;")

        vbox = QVBoxLayout(dialog)
        vbox.setSpacing(14)
        vbox.setContentsMargins(24, 24, 24, 24)

        title = QLabel("📱 Run on Android Phone")
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #1a73e8;")
        vbox.addWidget(title)

        desc = QLabel(
            "Scan the QR code below with your Android camera to launch Ink2Excel on your phone. "
            "Includes <b>direct photo clicking</b> with your camera and saves converted Excel files "
            "directly into your phone's <b>Downloads</b> folder."
        )
        desc.setWordWrap(True)
        desc.setStyleSheet("color: #5f6368; font-size: 13px; line-height: 1.4;")
        vbox.addWidget(desc)

        # QR Code Display
        qr_label = QLabel()
        qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        try:
            resp = urllib.request.urlopen(f"http://127.0.0.1:{srv.port}/qr", timeout=3)
            qr_bytes = resp.read()
            qimg = QImage.fromData(qr_bytes)
            pix = QPixmap.fromImage(qimg).scaled(220, 220, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            qr_label.setPixmap(pix)
        except Exception:
            qr_label.setText(f"[QR Code: {url}]")
        vbox.addWidget(qr_label)

        # Direct Link URL
        url_label = QLabel(f"<b>URL:</b> <a href='{url}'>{url}</a>")
        url_label.setTextFormat(Qt.TextFormat.RichText)
        url_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        url_label.setOpenExternalLinks(True)
        url_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        url_label.setStyleSheet("font-size: 14px; color: #1a73e8; padding: 6px; background: #e8f0fe; border-radius: 8px;")
        vbox.addWidget(url_label)

        # Buttons
        btn_box = QHBoxLayout()
        btn_open = QPushButton("Open in Browser")
        btn_open.clicked.connect(lambda: subprocess.Popen(["explorer", url] if sys.platform == "win32" else ["xdg-open", url]))
        btn_box.addWidget(btn_open)

        btn_close = QPushButton("Done")
        btn_close.clicked.connect(dialog.accept)
        btn_box.addWidget(btn_close)

        vbox.addLayout(btn_box)
        dialog.exec()
