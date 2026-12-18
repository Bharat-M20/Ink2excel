"""Unit and integration tests for Phase 8H: Intelligent Document Understanding Pipeline."""

import pytest
import numpy as np
from pathlib import Path
from unittest.mock import MagicMock

from ink2excel.core.image_quality import (
    assess_image_quality,
    detect_orthogonal_orientation,
    correct_orientation_and_deskew,
    ImageQualityReport,
)
from ink2excel.core.document_understanding import (
    IntelligentDocumentPipeline,
    ColumnUnderstanding,
    MultiLevelConfidenceReport,
    DocumentUnderstandingResult,
)
from ink2excel.core.table_detection import BoundingBox, CellInfo, TableLayout
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.document_layout import DocumentHeading, DocumentFooter, StructuredDocument
from ink2excel.core.handwriting_recognition import RecognitionResult
from ink2excel.export.excel_generator import ExcelGenerator


def test_image_quality_assessment_metrics():
    """Verify quantitative blur, contrast, and exposure assessment."""
    # 1. Clean synthetic high-contrast document image
    img_sharp = np.full((300, 400), 255, dtype=np.uint8)
    # Add dark text-like strokes
    img_sharp[50:60, 50:200] = 0
    img_sharp[100:110, 50:200] = 0
    img_sharp[150:160, 50:200] = 0

    report = assess_image_quality(img_sharp)
    assert isinstance(report, ImageQualityReport)
    assert report.blur_score > 0
    assert report.contrast_score > 0
    assert report.exposure_status == "good"
    assert report.overall_quality in ("excellent", "good", "acceptable")
    assert 0.0 <= report.quality_score <= 1.0

    # 2. Severely blurry image (uniform gray / blurred)
    img_blur = np.full((300, 400), 128, dtype=np.uint8)
    report_blur = assess_image_quality(img_blur)
    assert report_blur.is_blurry is True
    assert report_blur.blur_score < 60.0
    assert any("blurry" in rec.lower() for rec in report_blur.recommendations)

    # 3. Underexposed image (too dark)
    img_dark = np.full((300, 400), 30, dtype=np.uint8)
    report_dark = assess_image_quality(img_dark)
    assert report_dark.exposure_status == "underexposed"
    assert any("dark" in rec.lower() or "lighting" in rec.lower() for rec in report_dark.recommendations)


def test_orthogonal_orientation_detection_and_correction():
    """Verify detection of orientation and correction."""
    # Standard horizontal lines (0 deg)
    h_img = np.full((300, 400), 255, dtype=np.uint8)
    for y in (50, 100, 150, 200, 250):
        h_img[y:y+2, 20:380] = 0

    rot = detect_orthogonal_orientation(h_img)
    assert rot == 0

    # Correct orientation on normal image returns identical dimensions
    corrected = correct_orientation_and_deskew(h_img, fine_skew_deg=0.0, orthogonal_deg=0)
    assert corrected.shape == h_img.shape


def test_column_semantics_standard_and_custom_headers():
    """Verify column semantic type inference for standard and unfamiliar column headers."""
    # 1. Standard headers
    t1, conf1, meth1, custom1 = IntelligentDocumentPipeline._infer_column_semantics("Amount ($)", ["450.00", "1200.50", "89.99"])
    assert t1 == "amount"
    assert conf1 >= 0.90
    assert custom1 is False

    t2, conf2, meth2, custom2 = IntelligentDocumentPipeline._infer_column_semantics("Date", ["15/03/2026", "16/03/2026", "18/03/2026"])
    assert t2 == "date"
    assert conf2 >= 0.90

    t3, conf3, meth3, custom3 = IntelligentDocumentPipeline._infer_column_semantics("Status", ["Paid", "Pending", "Overdue"])
    assert t3 == "status"
    assert conf3 >= 0.90

    # 2. Unfamiliar / Domain-specific custom headers (must not fail or default blindly)
    # A. Custom numeric/code column: "Patient MRN" with leading zeros
    t4, conf4, meth4, custom4 = IntelligentDocumentPipeline._infer_column_semantics("Patient MRN", ["0045812", "0098231", "0012944"])
    assert t4 == "identifier"
    assert custom4 is True

    # B. Custom contact column: "Shipping Tel" with phone numbers
    t5, conf5, meth5, custom5 = IntelligentDocumentPipeline._infer_column_semantics("Shipping Tel", ["555-123-4567", "555-987-6543", "555-321-7654"])
    assert t5 == "phone"

    # C. Custom percentage column: "Profit Margin" with percentages
    t6, conf6, meth6, custom6 = IntelligentDocumentPipeline._infer_column_semantics("Profit Margin", ["25.5%", "18.0%", "32.4%"])
    assert t6 == "percentage"

    # D. Unfamiliar general text header
    t7, conf7, meth7, custom7 = IntelligentDocumentPipeline._infer_column_semantics("Inspection Remarks", ["Clear", "Minor scratch", "Passed inspection"])
    assert t7 == "text"
    assert custom7 is True


def test_document_relationships():
    """Verify heading-to-table semantic relationships."""
    title = DocumentHeading(text="Quarterly Financial Summary", level="title")
    subtitle = DocumentHeading(text="Q3 2026 (July - September)", level="subtitle")
    footer = DocumentFooter(text="Total: $125,000.00", category="total")
    notes = [DocumentFooter(text="* Audited by KPMG", category="note")]

    table = StructuredTable(num_rows=2, num_cols=2, mode="ruled", cells=[])

    rel = IntelligentDocumentPipeline._determine_document_relationships(title, subtitle, table, notes, footer)
    assert rel["title_relationship"] == "primary_subject"
    assert rel["subtitle_relationship"] == "temporal_scope"
    assert rel["footer_relationship"] == "aggregation"
    assert rel["notes_relationship"] == "contextual_annotation"


def test_multi_level_confidence_scoring():
    """Verify multi-level confidence scoring across OCR, Header, Row, Col, and Table."""
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(10, 10, 50, 25), text="Product", confidence=0.95),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(70, 10, 50, 25), text="Price", confidence=0.92),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(10, 45, 50, 25), text="Laptop", confidence=0.91),
            CellInfo(row_idx=1, col_idx=1, bbox=BoundingBox(70, 45, 50, 25), text="950.00", confidence=0.89),
        ],
    ]
    table = StructuredTable(num_rows=2, num_cols=2, mode="ruled", cells=cells)
    from ink2excel.core.document_layout import DocumentLayout
    layout = DocumentLayout(mode="ruled")

    rep = IntelligentDocumentPipeline._compute_multilevel_confidence(table, layout)
    assert isinstance(rep, MultiLevelConfidenceReport)
    assert 0.80 <= rep.ocr_confidence <= 1.0
    assert 0.70 <= rep.header_detection_confidence <= 1.0
    assert 0.70 <= rep.row_detection_confidence <= 1.0
    assert 0.70 <= rep.column_assignment_confidence <= 1.0
    assert 0.75 <= rep.overall_table_confidence <= 1.0

    # Cells should have multi-level scores assigned
    for row in table.cells:
        for c in row:
            assert hasattr(c, "ocr_confidence")
            assert hasattr(c, "header_confidence")
            assert hasattr(c, "row_confidence")
            assert hasattr(c, "col_confidence")
            assert hasattr(c, "overall_confidence")
            assert hasattr(c, "requires_human_review")


def test_intelligent_document_pipeline_workflow(tmp_path):
    """Test full pipeline workflow with mocked OCR."""
    # Create test image
    img = np.full((250, 350, 3), 255, dtype=np.uint8)
    # Draw ruled grid
    img[40:42, 20:320] = 0
    img[80:82, 20:320] = 0
    img[120:122, 20:320] = 0
    img[40:120, 20:22] = 0
    img[40:120, 170:172] = 0
    img[40:120, 318:320] = 0

    mock_rec = MagicMock()
    canned = RecognitionResult(text="Data", confidence=0.95, is_empty=False, is_uncertain=False, raw_text="Data")
    mock_rec.recognize_crop.return_value = canned
    mock_rec.recognize_crops_batch.side_effect = lambda crops, **kwargs: [canned] * len(crops)

    pipeline = IntelligentDocumentPipeline(recognition_service=mock_rec)
    progress_calls = []

    res = pipeline.process_document(
        image_source=img,
        progress_callback=lambda pct, msg: progress_calls.append((pct, msg)),
    )

    assert isinstance(res, DocumentUnderstandingResult)
    assert res.quality_report is not None
    assert res.confidence_report is not None
    assert res.structured_doc.num_rows > 0
    assert len(progress_calls) >= 5
    assert progress_calls[-1][0] == 100


def test_excel_generation_with_document_understanding(tmp_path):
    """Test Excel generation formatting with document headings, types, and alignments."""
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 50, 20), text="Transaction", semantic_type="identifier"),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(50, 0, 50, 20), text="Date", semantic_type="date"),
            CellInfo(row_idx=0, col_idx=2, bbox=BoundingBox(100, 0, 50, 20), text="Amount", semantic_type="amount"),
            CellInfo(row_idx=0, col_idx=3, bbox=BoundingBox(150, 0, 50, 20), text="Status", semantic_type="status"),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(0, 20, 50, 20), text="00412", semantic_type="identifier"),
            CellInfo(row_idx=1, col_idx=1, bbox=BoundingBox(50, 20, 50, 20), text="15/03/2026", semantic_type="date"),
            CellInfo(row_idx=1, col_idx=2, bbox=BoundingBox(100, 20, 50, 20), text="450.00", semantic_type="amount"),
            CellInfo(row_idx=1, col_idx=3, bbox=BoundingBox(150, 20, 50, 20), text="Paid", semantic_type="status"),
        ],
    ]
    table = StructuredTable(num_rows=2, num_cols=4, mode="ruled", cells=cells)
    doc = StructuredDocument(
        title=DocumentHeading(text="Financial Ledger Report", level="title"),
        subtitle=DocumentHeading(text="March 2026", level="subtitle"),
        table=table,
        num_rows=2,
        num_cols=4,
        mode="ruled",
        cells=cells,
    )

    gen = ExcelGenerator(output_dir=tmp_path)
    out_file = tmp_path / "test_doc_understanding.xlsx"
    gen.generate_excel(doc, out_file)

    assert out_file.exists()
    import openpyxl
    wb = openpyxl.load_workbook(out_file)
    ws = wb.active
    assert ws.cell(row=1, column=1).value == "Financial Ledger Report"
    assert ws.cell(row=2, column=1).value == "March 2026"
    # Row 4 is header
    assert ws.cell(row=4, column=1).value == "Transaction"
    # Row 5 is data: leading zero preserved
    assert ws.cell(row=5, column=1).value == "00412"
    assert ws.cell(row=5, column=3).value == 450.0
    wb.close()
