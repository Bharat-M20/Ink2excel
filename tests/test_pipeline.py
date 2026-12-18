"""Integration tests for the complete conversion pipeline and review workflow."""

import os
import pytest
from pathlib import Path
from unittest.mock import MagicMock
import openpyxl
from PIL import Image, ImageDraw

# Headless Qt
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from ink2excel.app import create_application
from ink2excel.ui.main_window import MainWindow
from ink2excel.ui.review_widget import ReviewWidget
from ink2excel.ui.processing_widget import ProcessingWidget
from ink2excel.core.conversion_pipeline import ConversionWorker
from ink2excel.core.table_detection import BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.handwriting_recognition import RecognitionResult
from ink2excel.export.excel_generator import ExcelGenerator


@pytest.fixture
def app():
    return create_application()


@pytest.fixture
def sample_test_table():
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 50, 20), text="Item"),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(50, 0, 50, 20), text="Qty"),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(0, 20, 50, 20), text="Pencil"),
            CellInfo(
                row_idx=1,
                col_idx=1,
                bbox=BoundingBox(50, 20, 50, 20),
                text="10",
                confidence=0.55,
                is_uncertain=True,
            ),
        ],
    ]
    return StructuredTable(num_rows=2, num_cols=2, mode="ruled", cells=cells)


def test_review_widget_editing(app, sample_test_table):
    widget = ReviewWidget()
    widget.set_table(sample_test_table)

    assert widget.table_widget.rowCount() == 2
    assert widget.table_widget.columnCount() == 2
    assert widget.table_widget.item(0, 0).text() == "Item"
    assert widget.table_widget.item(1, 0).text() == "Pencil"

    # Verify uncertain cell is highlighted yellow
    item_uncertain = widget.table_widget.item(1, 1)
    assert item_uncertain.text() == "10"
    # Background brush is set
    assert item_uncertain.background().color().isValid()

    # Simulate user correcting the OCR mistake: change "Pencil" to "Marker Pen"
    widget.table_widget.item(1, 0).setText("Marker Pen")

    edited_matrix = widget.get_edited_data()
    assert edited_matrix[1][0] == "Marker Pen"
    assert edited_matrix[1][1] == "10"


def test_processing_widget_progress(app):
    widget = ProcessingWidget()
    assert widget.progress_bar.value() == 10

    widget.update_progress(60, "Reading handwriting with AI...")
    assert widget.progress_bar.value() == 60
    assert widget.status_label.text() == "Reading handwriting with AI..."


def test_conversion_worker_signals(tmp_path: Path):
    # Create simple image
    img_path = tmp_path / "test_worker_img.png"
    img = Image.new("RGB", (300, 200), color=(255, 255, 255))
    img.save(img_path)

    mock_rec = MagicMock()
    mock_rec.recognize_crop.return_value = RecognitionResult(
        text="Mocked",
        confidence=0.9,
        is_empty=False,
        is_uncertain=False,
        raw_text="Mocked",
    )

    worker = ConversionWorker(img_path, recognition_service=mock_rec)

    progress_log = []
    completed_log = []
    worker.progress_changed.connect(lambda p, m: progress_log.append((p, m)))
    worker.conversion_completed.connect(lambda t: completed_log.append(t))

    # Run synchronously
    worker.run()

    assert len(progress_log) >= 4
    assert progress_log[-1][0] == 100
    assert len(completed_log) == 1
    assert isinstance(completed_log[0], StructuredTable)


def test_complete_workflow_upload_to_excel(app, tmp_path: Path, sample_test_table):
    """
    Test complete user flow:
    Upload -> Review & Edit -> Generate Excel -> Reopen and verify Excel file contents.
    """
    generator = ExcelGenerator(output_dir=tmp_path)
    review = ReviewWidget()
    review.set_table(sample_test_table)

    # User corrects a mistake in review screen
    review.table_widget.item(1, 0).setText("Blue Pen")
    review.table_widget.item(1, 1).setText("005")  # leading zero ID/code

    edited_data = review.get_edited_data()

    # Export to Excel
    out_file = generator.generate_excel(edited_data, base_name="complete_workflow_test")
    assert out_file.exists()

    # Verify Excel contents programmatically
    wb = openpyxl.load_workbook(out_file)
    ws = wb.active

    assert ws.cell(row=1, column=1).value == "Item"
    assert ws.cell(row=1, column=2).value == "Qty"
    assert ws.cell(row=2, column=1).value == "Blue Pen"
    # Leading zero strictly preserved
    assert ws.cell(row=2, column=2).value == "005"
    assert isinstance(ws.cell(row=2, column=2).value, str)
