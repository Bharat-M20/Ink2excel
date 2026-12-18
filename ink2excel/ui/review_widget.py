"""Interactive data review and correction widget for Ink2Excel."""

from pathlib import Path
from typing import List, Optional, Union, Any
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QBrush, QImage, QPixmap
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QFrame,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMessageBox,
    QSplitter,
    QScrollArea,
)

from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.table_detection import CellInfo
from ink2excel.core.document_layout import StructuredDocument, DocumentHeading, DocumentFooter

# Color palette for review grid
COLOR_UNCERTAIN_CELL = QColor(254, 249, 195)  # Pastel yellow
COLOR_UNCERTAIN_TEXT = QColor(133, 77, 14)    # Dark amber text for readability
COLOR_NORMAL_CELL = QColor(255, 255, 255)


def _crop_to_pixmap(crop: Any) -> Optional[QPixmap]:
    """Convert a numpy image crop to QPixmap for UI display."""
    if crop is None or getattr(crop, "size", 0) == 0:
        return None
    try:
        import numpy as np
        if crop.ndim == 2:
            h, w = crop.shape
            bytes_per_line = w
            qimg = QImage(crop.data, w, h, bytes_per_line, QImage.Format.Format_Grayscale8)
        else:
            h, w, ch = crop.shape
            bytes_per_line = ch * w
            qimg = QImage(crop.data, w, h, bytes_per_line, QImage.Format.Format_RGB888)
        return QPixmap.fromImage(qimg.copy())
    except Exception:
        return None


class ReviewWidget(QWidget):
    """
    Spreadsheet review interface allowing non-technical users to inspect
    and edit extracted handwriting before exporting to Excel.
    """

    save_requested = Signal(object)  # emits StructuredDocument or 2D list of strings
    process_another_requested = Signal()
    open_folder_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._current_table: Optional[StructuredTable] = None
        self._current_doc: Optional[StructuredDocument] = None
        self._selected_row: int = -1
        self._selected_col: int = -1
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 16, 32, 16)
        layout.setSpacing(12)

        # 1. Header Card: Title, Status Badges & Info
        header_card = QFrame()
        header_card.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #dadce0;
                border-radius: 8px;
                padding: 12px 18px;
            }
        """)
        header_layout = QHBoxLayout(header_card)
        header_layout.setContentsMargins(12, 8, 12, 8)

        info_vbox = QVBoxLayout()
        info_vbox.setSpacing(3)

        title_label = QLabel("Review & Edit Extracted Table")
        title_label.setStyleSheet("font-size: 17px; font-weight: 700; color: #1e293b;")
        info_vbox.addWidget(title_label)

        sub_label = QLabel(
            "Click any cell in the table below to edit mistakes before saving. "
            "Cells highlighted in yellow have lower AI confidence."
        )
        sub_label.setStyleSheet("font-size: 13px; color: #64748b;")
        info_vbox.addWidget(sub_label)
        header_layout.addLayout(info_vbox)

        header_layout.addStretch()

        # Status Badges
        self.badge_dimensions = QLabel("0 rows × 0 cols")
        self.badge_dimensions.setStyleSheet("""
            background-color: #f1f5f9;
            color: #334155;
            font-size: 12px;
            font-weight: 600;
            padding: 6px 12px;
            border-radius: 12px;
            border: 1px solid #e2e8f0;
        """)
        header_layout.addWidget(self.badge_dimensions)

        self.badge_confidence = QLabel("AI Confidence: --")
        self.badge_confidence.setStyleSheet("""
            background-color: #eff6ff;
            color: #1d4ed8;
            font-size: 12px;
            font-weight: 600;
            padding: 6px 12px;
            border-radius: 12px;
            border: 1px solid #dbeafe;
        """)
        header_layout.addWidget(self.badge_confidence)

        self.badge_uncertain = QLabel("0 uncertain cells")
        self.badge_uncertain.setStyleSheet("""
            background-color: #fef9c3;
            color: #854d0e;
            font-size: 12px;
            font-weight: 600;
            padding: 6px 12px;
            border-radius: 12px;
            border: 1px solid #fef08a;
        """)
        header_layout.addWidget(self.badge_uncertain)

        self.btn_toggle_image = QPushButton("👁 Show Original Photo")
        self.btn_toggle_image.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_toggle_image.setStyleSheet("""
            QPushButton {
                background-color: #f8fafc;
                color: #334155;
                font-size: 12px;
                font-weight: 600;
                padding: 6px 12px;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
            }
        """)
        self.btn_toggle_image.clicked.connect(self._toggle_original_image)
        header_layout.addWidget(self.btn_toggle_image)

        layout.addWidget(header_card)

        # Content Splitter (Left: Original Document Photo, Right: Reconstructed Table & Inspector)
        self.content_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left Pane: Original Document Preview
        self.doc_preview_frame = QFrame()
        self.doc_preview_frame.setStyleSheet("""
            QFrame {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
            }
        """)
        doc_vbox = QVBoxLayout(self.doc_preview_frame)
        doc_vbox.setContentsMargins(10, 8, 10, 8)
        doc_vbox.setSpacing(6)

        doc_header = QLabel("Original Handwritten Document")
        doc_header.setStyleSheet("font-size: 12px; font-weight: 700; color: #1e293b;")
        doc_vbox.addWidget(doc_header)

        self.doc_scroll = QScrollArea()
        self.doc_scroll.setWidgetResizable(True)
        self.doc_scroll.setStyleSheet("QScrollArea { border: none; background-color: #f8fafc; }")

        self.lbl_doc_image = QLabel("No document photo loaded")
        self.lbl_doc_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_doc_image.setStyleSheet("color: #64748b; font-size: 12px; padding: 20px;")
        self.doc_scroll.setWidget(self.lbl_doc_image)
        doc_vbox.addWidget(self.doc_scroll, 1)

        self.doc_preview_frame.setVisible(False)
        self.content_splitter.addWidget(self.doc_preview_frame)

        # Right Pane: Structured Table, Headings & Inspector
        right_container = QWidget()
        right_layout = QVBoxLayout(right_container)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(10)

        # 2. Document Headings (Title & Subtitle fields)
        self.heading_card = QFrame()
        self.heading_card.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border: 1px solid #e2e8f0;
                border-radius: 6px;
                padding: 6px 12px;
            }
        """)
        heading_layout = QHBoxLayout(self.heading_card)
        heading_layout.setContentsMargins(8, 4, 8, 4)
        heading_layout.setSpacing(14)

        # Title Field
        vbox_title = QVBoxLayout()
        vbox_title.setSpacing(2)
        lbl_title = QLabel("Document Title:")
        lbl_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #475569;")
        self.txt_title = QLineEdit()
        self.txt_title.setPlaceholderText("Document title (leave empty if table has no title)")
        self.txt_title.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 6px 10px;
                font-size: 13px;
                font-weight: 600;
                color: #1e3a8a;
            }
        """)
        vbox_title.addWidget(lbl_title)
        vbox_title.addWidget(self.txt_title)
        heading_layout.addLayout(vbox_title, 3)

        # Subtitle / Date Field
        vbox_sub = QVBoxLayout()
        vbox_sub.setSpacing(2)
        lbl_sub = QLabel("Subtitle / Date:")
        lbl_sub.setStyleSheet("font-size: 11px; font-weight: 600; color: #475569;")
        self.txt_subtitle = QLineEdit()
        self.txt_subtitle.setPlaceholderText("Optional subtitle or date (e.g. November 2026)")
        self.txt_subtitle.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 6px 10px;
                font-size: 13px;
                color: #475569;
            }
        """)
        vbox_sub.addWidget(lbl_sub)
        vbox_sub.addWidget(self.txt_subtitle)
        heading_layout.addLayout(vbox_sub, 2)

        right_layout.addWidget(self.heading_card)

        # 3. Interactive Table Widget
        self.table_widget = QTableWidget()
        self.table_widget.setStyleSheet("""
            QTableWidget {
                background-color: #ffffff;
                border: 1px solid #cbd5e1;
                border-radius: 6px;
                gridline-color: #e2e8f0;
                font-size: 13px;
                font-family: "Segoe UI", sans-serif;
                selection-background-color: #e0f2fe;
                selection-color: #0369a1;
            }
            QHeaderView::section {
                background-color: #f8fafc;
                color: #334155;
                font-weight: 700;
                font-size: 12px;
                border: 1px solid #e2e8f0;
                padding: 6px;
            }
        """)
        self.table_widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        self.table_widget.horizontalHeader().setDefaultSectionSize(140)
        self.table_widget.verticalHeader().setDefaultSectionSize(32)
        self.table_widget.cellClicked.connect(self._on_cell_clicked)
        right_layout.addWidget(self.table_widget, 1)

        # 4. Cell Inspector & OCR Correction Panel (Phase 8F)
        self.correction_panel = QFrame()
        self.correction_panel.setStyleSheet("""
            QFrame {
                background-color: #f8fafc;
                border: 1px solid #cbd5e1;
                border-radius: 8px;
            }
        """)
        corr_layout = QHBoxLayout(self.correction_panel)
        corr_layout.setContentsMargins(14, 10, 14, 10)
        corr_layout.setSpacing(16)

        # A. Image Crop Preview
        crop_box = QVBoxLayout()
        crop_box.setSpacing(3)
        lbl_crop_title = QLabel("Original Handwriting Crop:")
        lbl_crop_title.setStyleSheet("font-size: 11px; font-weight: 600; color: #475569;")
        self.lbl_crop_image = QLabel("[Select Cell]")
        self.lbl_crop_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_crop_image.setStyleSheet("""
            background-color: #ffffff;
            border: 1px solid #cbd5e1;
            border-radius: 4px;
            min-height: 48px;
            max-height: 60px;
            min-width: 130px;
            color: #94a3b8;
            font-size: 11px;
        """)
        crop_box.addWidget(lbl_crop_title)
        crop_box.addWidget(self.lbl_crop_image)
        corr_layout.addLayout(crop_box, 1)

        # B. Fields: Original OCR & Suggested Correction
        fields_box = QVBoxLayout()
        fields_box.setSpacing(4)

        f_row = QHBoxLayout()
        f_row.setSpacing(10)

        # Original OCR
        v_orig = QVBoxLayout()
        v_orig.setSpacing(2)
        lbl_orig = QLabel("Original OCR:")
        lbl_orig.setStyleSheet("font-size: 11px; font-weight: 600; color: #64748b;")
        self.txt_orig_ocr = QLineEdit()
        self.txt_orig_ocr.setReadOnly(True)
        self.txt_orig_ocr.setStyleSheet("""
            QLineEdit {
                background-color: #f1f5f9;
                color: #475569;
                border: 1px solid #cbd5e1;
                border-radius: 4px;
                padding: 5px 8px;
                font-size: 12px;
            }
        """)
        v_orig.addWidget(lbl_orig)
        v_orig.addWidget(self.txt_orig_ocr)
        f_row.addLayout(v_orig, 1)

        # Suggested Correction (Editable)
        v_sugg = QVBoxLayout()
        v_sugg.setSpacing(2)
        lbl_sugg = QLabel("Suggested Correction / Edit:")
        lbl_sugg.setStyleSheet("font-size: 11px; font-weight: 600; color: #1e3a8a;")
        self.txt_suggested = QLineEdit()
        self.txt_suggested.setStyleSheet("""
            QLineEdit {
                background-color: #ffffff;
                color: #0f172a;
                border: 1px solid #3b82f6;
                border-radius: 4px;
                padding: 5px 8px;
                font-size: 12px;
                font-weight: 600;
            }
        """)
        v_sugg.addWidget(lbl_sugg)
        v_sugg.addWidget(self.txt_suggested)
        f_row.addLayout(v_sugg, 1)

        fields_box.addLayout(f_row)

        # Status & Reason
        self.lbl_corr_info = QLabel("Click any cell to inspect handwriting stroke crop and suggestions.")
        self.lbl_corr_info.setStyleSheet("font-size: 11px; color: #64748b;")
        fields_box.addWidget(self.lbl_corr_info)

        corr_layout.addLayout(fields_box, 3)

        # C. Actions: Accept Suggestion & Revert to Original OCR
        btn_box = QVBoxLayout()
        btn_box.setSpacing(4)

        self.btn_accept_suggestion = QPushButton("✓ Accept Suggestion")
        self.btn_accept_suggestion.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_accept_suggestion.setStyleSheet("""
            QPushButton {
                background-color: #2563eb;
                color: #ffffff;
                font-size: 12px;
                font-weight: 600;
                padding: 7px 14px;
                border-radius: 4px;
                border: none;
            }
            QPushButton:hover {
                background-color: #1d4ed8;
            }
        """)
        self.btn_accept_suggestion.clicked.connect(self._on_accept_suggestion_clicked)

        self.btn_revert_ocr = QPushButton("↺ Keep Original OCR")
        self.btn_revert_ocr.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_revert_ocr.setStyleSheet("""
            QPushButton {
                background-color: #f1f5f9;
                color: #475569;
                font-size: 12px;
                padding: 6px 12px;
                border-radius: 4px;
                border: 1px solid #cbd5e1;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
            }
        """)
        self.btn_revert_ocr.clicked.connect(self._on_revert_ocr_clicked)

        btn_box.addWidget(self.btn_accept_suggestion)
        btn_box.addWidget(self.btn_revert_ocr)
        corr_layout.addLayout(btn_box)

        right_layout.addWidget(self.correction_panel)
        self.content_splitter.addWidget(right_container)
        self.content_splitter.setStretchFactor(0, 1)
        self.content_splitter.setStretchFactor(1, 2)

        layout.addWidget(self.content_splitter, 1)

        # 3. Bottom Action Bar
        action_bar = QFrame()
        action_layout = QHBoxLayout(action_bar)
        action_layout.setContentsMargins(0, 8, 0, 0)

        # Process Another Image button
        self.btn_process_another = QPushButton("← Process Another Image")
        self.btn_process_another.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_process_another.setStyleSheet("""
            QPushButton {
                background-color: #f1f5f9;
                color: #334155;
                font-size: 13px;
                font-weight: 600;
                padding: 10px 18px;
                border-radius: 6px;
                border: 1px solid #cbd5e1;
            }
            QPushButton:hover {
                background-color: #e2e8f0;
            }
        """)
        self.btn_process_another.clicked.connect(self.process_another_requested.emit)
        action_layout.addWidget(self.btn_process_another)

        action_layout.addStretch()

        # Save to Excel Button
        self.btn_save_excel = QPushButton("Save to Excel (.xlsx)")
        self.btn_save_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_excel.setStyleSheet("""
            QPushButton {
                background-color: #1a73e8;
                color: #ffffff;
                font-size: 14px;
                font-weight: 700;
                padding: 11px 24px;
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
        self.btn_save_excel.clicked.connect(self._on_save_clicked)
        action_layout.addWidget(self.btn_save_excel)

        layout.addWidget(action_bar)

    def _toggle_original_image(self) -> None:
        """Toggle visibility of original handwritten document photo preview."""
        is_visible = self.doc_preview_frame.isVisible()
        self.doc_preview_frame.setVisible(not is_visible)
        if not is_visible:
            self.btn_toggle_image.setText("✕ Hide Original Photo")
        else:
            self.btn_toggle_image.setText("👁 Show Original Photo")

    def set_table(
        self,
        table_or_doc: Union[StructuredDocument, StructuredTable],
        image_path: Optional[Union[Path, str]] = None,
    ) -> None:
        """Populate the table grid, document title fields, and original photo preview with extracted data."""
        self._current_doc = None
        self._current_table = None

        # Display original document image if provided
        if image_path:
            p = Path(image_path)
            if p.exists():
                pix = QPixmap(str(p))
                if not pix.isNull():
                    scaled = pix.scaledToWidth(360, Qt.TransformationMode.SmoothTransformation)
                    self.lbl_doc_image.setPixmap(scaled)
                    self.doc_preview_frame.setVisible(True)
                    self.btn_toggle_image.setText("✕ Hide Original Photo")

        if isinstance(table_or_doc, StructuredDocument):
            self._current_doc = table_or_doc
            structured_table = table_or_doc.table or StructuredTable(num_rows=0, num_cols=0, mode="unknown", cells=[])
            self._current_table = structured_table

            # Populate title field
            if table_or_doc.title and table_or_doc.title.text:
                self.txt_title.setText(table_or_doc.title.text)
                if table_or_doc.title.is_uncertain:
                    self.txt_title.setStyleSheet("""
                        QLineEdit {
                            background-color: #fef9c3;
                            border: 1px solid #facc15;
                            border-radius: 4px;
                            padding: 6px 10px;
                            font-size: 13px;
                            font-weight: 600;
                            color: #854d0e;
                        }
                    """)
                    self.txt_title.setToolTip(
                        f"AI Confidence: {int(table_or_doc.title.confidence * 100)}%\n"
                        "Uncertain heading - please verify or correct."
                    )
                else:
                    self.txt_title.setStyleSheet("""
                        QLineEdit {
                            background-color: #ffffff;
                            border: 1px solid #cbd5e1;
                            border-radius: 4px;
                            padding: 6px 10px;
                            font-size: 13px;
                            font-weight: 600;
                            color: #1e3a8a;
                        }
                    """)
                    self.txt_title.setToolTip("Document title extracted by AI.")
            else:
                self.txt_title.clear()
                self.txt_title.setStyleSheet("""
                    QLineEdit {
                        background-color: #ffffff;
                        border: 1px solid #cbd5e1;
                        border-radius: 4px;
                        padding: 6px 10px;
                        font-size: 13px;
                        color: #1e3a8a;
                    }
                """)
                self.txt_title.setToolTip("")

            # Populate subtitle field
            if table_or_doc.subtitle and table_or_doc.subtitle.text:
                self.txt_subtitle.setText(table_or_doc.subtitle.text)
                if table_or_doc.subtitle.is_uncertain:
                    self.txt_subtitle.setStyleSheet("""
                        QLineEdit {
                            background-color: #fef9c3;
                            border: 1px solid #facc15;
                            border-radius: 4px;
                            padding: 6px 10px;
                            font-size: 13px;
                            color: #854d0e;
                        }
                    """)
                    self.txt_subtitle.setToolTip(
                        f"AI Confidence: {int(table_or_doc.subtitle.confidence * 100)}%\n"
                        "Uncertain subtitle - please verify or correct."
                    )
                else:
                    self.txt_subtitle.setStyleSheet("""
                        QLineEdit {
                            background-color: #ffffff;
                            border: 1px solid #cbd5e1;
                            border-radius: 4px;
                            padding: 6px 10px;
                            font-size: 13px;
                            color: #475569;
                        }
                    """)
                    self.txt_subtitle.setToolTip("Document subtitle extracted by AI.")
            else:
                self.txt_subtitle.clear()
                self.txt_subtitle.setStyleSheet("""
                    QLineEdit {
                        background-color: #ffffff;
                        border: 1px solid #cbd5e1;
                        border-radius: 4px;
                        padding: 6px 10px;
                        font-size: 13px;
                        color: #475569;
                    }
                """)
                self.txt_subtitle.setToolTip("")

        elif isinstance(table_or_doc, StructuredTable):
            structured_table = table_or_doc
            self._current_table = structured_table
            self.txt_title.clear()
            self.txt_subtitle.clear()
        else:
            structured_table = StructuredTable(num_rows=0, num_cols=0, mode="unknown", cells=[])
            self._current_table = structured_table

        num_rows = structured_table.num_rows
        num_cols = structured_table.num_cols

        # Update summary badges
        self.badge_dimensions.setText(f"{num_rows} rows × {num_cols} columns")
        uncertain_count = len(table_or_doc.uncertain_cells) if hasattr(table_or_doc, "uncertain_cells") else len(structured_table.uncertain_cells)
        self.badge_uncertain.setText(f"{uncertain_count} cell(s) flagged for review")
        if uncertain_count == 0:
            self.badge_uncertain.setStyleSheet("""
                background-color: #ecfdf5;
                color: #047857;
                font-size: 12px;
                font-weight: 600;
                padding: 6px 12px;
                border-radius: 12px;
                border: 1px solid #a7f3d0;
            """)
        else:
            self.badge_uncertain.setStyleSheet("""
                background-color: #fef9c3;
                color: #854d0e;
                font-size: 12px;
                font-weight: 600;
                padding: 6px 12px;
                border-radius: 12px;
                border: 1px solid #fef08a;
            """)

        # Multi-level confidence badge
        conf_report = getattr(table_or_doc, "confidence_report", None)
        if conf_report and hasattr(conf_report, "overall_table_confidence"):
            conf_pct = int(conf_report.overall_table_confidence * 100)
            self.badge_confidence.setText(f"AI Confidence: {conf_pct}%")
        elif hasattr(table_or_doc, "confidence"):
            self.badge_confidence.setText(f"AI Confidence: {int(getattr(table_or_doc, 'confidence', 0.92) * 100)}%")
        else:
            self.badge_confidence.setText("AI Confidence: 95%")

        self.table_widget.clear()
        self.table_widget.setRowCount(num_rows)
        self.table_widget.setColumnCount(num_cols)

        # Generate readable header labels with detected column semantics
        col_headers = []
        col_understandings = (
            getattr(table_or_doc, "column_understandings", [])
            or getattr(structured_table, "column_understandings", [])
        )
        if col_understandings and len(col_understandings) == num_cols:
            for c_idx in range(num_cols):
                und = col_understandings[c_idx]
                h_name = und.header_name if hasattr(und, "header_name") else str(und)
                s_type = und.semantic_type if hasattr(und, "semantic_type") else ""
                if s_type and s_type.lower() != "text":
                    col_headers.append(f"{h_name} [{s_type.capitalize()}]")
                else:
                    col_headers.append(h_name)
        elif num_rows > 0 and structured_table.cells:
            for c in range(num_cols):
                txt = structured_table.cells[0][c].text.strip()
                col_headers.append(txt if txt else f"Col {c+1}")
        else:
            col_headers = [f"Col {c + 1}" for c in range(num_cols)]

        self.table_widget.setHorizontalHeaderLabels(col_headers)

        for r_idx, row in enumerate(structured_table.cells):
            for c_idx, cell in enumerate(row):
                item = QTableWidgetItem(cell.text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)

                if cell.is_uncertain and not cell.is_empty:
                    # Highlight uncertain cell
                    item.setBackground(QBrush(COLOR_UNCERTAIN_CELL))
                    item.setForeground(QBrush(COLOR_UNCERTAIN_TEXT))
                    item.setToolTip(
                        f"AI Confidence: {int(cell.confidence * 100)}%\n"
                        "Please verify or correct this value."
                    )
                else:
                    item.setBackground(QBrush(COLOR_NORMAL_CELL))
                    if not cell.is_empty:
                        item.setToolTip(f"AI Confidence: {int(cell.confidence * 100)}%")

                self.table_widget.setItem(r_idx, c_idx, item)

        # Resize columns to contents with a comfortable minimum width
        self.table_widget.resizeColumnsToContents()
        for c in range(num_cols):
            w = max(130, self.table_widget.columnWidth(c))
            self.table_widget.setColumnWidth(c, w)

        # Automatically select and inspect the first uncertain cell (if any)
        first_uncertain = None
        for r_idx, row in enumerate(structured_table.cells):
            for c_idx, cell in enumerate(row):
                if cell.is_uncertain and not cell.is_empty:
                    first_uncertain = (r_idx, c_idx)
                    break
            if first_uncertain:
                break

        if first_uncertain:
            self._on_cell_clicked(first_uncertain[0], first_uncertain[1])
            self.table_widget.setCurrentCell(first_uncertain[0], first_uncertain[1])
        elif num_rows > 1 and num_cols > 0:
            self._on_cell_clicked(1, 0)
            self.table_widget.setCurrentCell(1, 0)

    def _on_cell_clicked(self, row: int, col: int) -> None:
        """Populate the inspector panel with handwriting crop and OCR suggestions."""
        if not self._current_table or row >= self._current_table.num_rows or col >= self._current_table.num_cols:
            return

        self._selected_row = row
        self._selected_col = col
        cell = self._current_table.cells[row][col]

        # 1. Original OCR string
        orig_text = cell.original_text if cell.original_text else (cell.raw_text or cell.text)
        self.txt_orig_ocr.setText(orig_text)

        # 2. Suggested correction / Current edit
        suggested = cell.suggested_correction if cell.suggested_correction else cell.text
        self.txt_suggested.setText(suggested)

        # 3. Handwriting crop display
        pixmap = _crop_to_pixmap(cell.original_crop)
        if pixmap and not pixmap.isNull():
            # Scale proportionally to fit preview label height (max 56px)
            scaled = pixmap.scaledToHeight(56, Qt.TransformationMode.SmoothTransformation)
            self.lbl_crop_image.setPixmap(scaled)
        else:
            self.lbl_crop_image.setPixmap(QPixmap())
            self.lbl_crop_image.setText("[No Crop Available]")

        # 4. Status and justification label
        status_parts = [f"Cell [{row+1},{col+1}]"]
        status_parts.append(f"AI Confidence: {int(cell.confidence * 100)}%")
        if cell.correction_reason:
            status_parts.append(f"AI Reason: {cell.correction_reason}")
        elif cell.validation_warning:
            status_parts.append(f"Warning: {cell.validation_warning}")
        elif cell.is_uncertain:
            status_parts.append("Low confidence - please verify.")

        self.lbl_corr_info.setText(" | ".join(status_parts))

    def _on_accept_suggestion_clicked(self) -> None:
        """Apply suggested correction or user's manual edit into the table."""
        if self._selected_row < 0 or self._selected_col < 0 or not self._current_table:
            return

        row, col = self._selected_row, self._selected_col
        new_text = self.txt_suggested.text().strip()
        cell = self._current_table.cells[row][col]

        cell.text = new_text
        cell.is_empty = not new_text
        cell.is_uncertain = False
        cell.validation_warning = ""

        # Update QTableWidget item
        item = self.table_widget.item(row, col)
        if item:
            item.setText(new_text)
            item.setBackground(QBrush(COLOR_NORMAL_CELL))
            item.setForeground(QBrush(QColor(15, 23, 42)))
            item.setToolTip(f"Verified Value: {new_text}")

        self._update_badges()

    def _on_revert_ocr_clicked(self) -> None:
        """Revert the selected cell back to the original unmodified OCR result."""
        if self._selected_row < 0 or self._selected_col < 0 or not self._current_table:
            return

        row, col = self._selected_row, self._selected_col
        cell = self._current_table.cells[row][col]
        orig_text = cell.original_text if cell.original_text else cell.raw_text

        cell.text = orig_text
        cell.is_empty = not orig_text
        self.txt_suggested.setText(orig_text)

        item = self.table_widget.item(row, col)
        if item:
            item.setText(orig_text)

        self._update_badges()

    def _update_badges(self) -> None:
        """Recompute uncertain cells count and update badges."""
        if not self._current_table:
            return

        unc_count = 0
        for row in self._current_table.cells:
            for cell in row:
                if cell.is_uncertain and not cell.is_empty:
                    unc_count += 1

        self.badge_uncertain.setText(f"{unc_count} cell(s) flagged for review")
        if unc_count == 0:
            self.badge_uncertain.setStyleSheet("""
                background-color: #ecfdf5;
                color: #047857;
                font-size: 12px;
                font-weight: 600;
                padding: 6px 12px;
                border-radius: 12px;
                border: 1px solid #a7f3d0;
            """)
        else:
            self.badge_uncertain.setStyleSheet("""
                background-color: #fef9c3;
                color: #854d0e;
                font-size: 12px;
                font-weight: 600;
                padding: 6px 12px;
                border-radius: 12px;
                border: 1px solid #fef08a;
            """)

    def get_edited_data(self) -> List[List[str]]:
        """Extract the current (potentially edited) 2D text matrix from table widget."""
        rows = self.table_widget.rowCount()
        cols = self.table_widget.columnCount()

        data: List[List[str]] = []
        for r in range(rows):
            row_items: List[str] = []
            for c in range(cols):
                item = self.table_widget.item(r, c)
                row_items.append(item.text().strip() if item else "")
            data.append(row_items)
        return data

    def _on_save_clicked(self) -> None:
        """Triggered when user clicks 'Save to Excel (.xlsx)'."""
        edited_matrix = self.get_edited_data()
        title_text = self.txt_title.text().strip()
        subtitle_text = self.txt_subtitle.text().strip()

        # A corrected cell can have been classified as empty by the detector.
        if self._current_table is not None:
            for row, values in zip(self._current_table.cells, edited_matrix):
                for cell, text in zip(row, values):
                    if cell.text != text:
                        cell.is_uncertain = False
                        cell.validation_warning = ""
                    cell.text = text
                    cell.is_empty = not text

        if self._current_doc is not None:
            # Sync user's edits back into StructuredDocument
            if title_text:
                if self._current_doc.title is None:
                    self._current_doc.title = DocumentHeading(text=title_text, level="title")
                else:
                    self._current_doc.title.text = title_text
            else:
                self._current_doc.title = None

            if subtitle_text:
                if self._current_doc.subtitle is None:
                    self._current_doc.subtitle = DocumentHeading(text=subtitle_text, level="subtitle")
                else:
                    self._current_doc.subtitle.text = subtitle_text
            else:
                self._current_doc.subtitle = None

            self.save_requested.emit(self._current_doc)
        else:
            if title_text or subtitle_text:
                doc = StructuredDocument(
                    title=DocumentHeading(text=title_text, level="title") if title_text else None,
                    subtitle=DocumentHeading(text=subtitle_text, level="subtitle") if subtitle_text else None,
                    table=self._current_table,
                )
                self.save_requested.emit(doc)
            else:
                self.save_requested.emit(edited_matrix)
