"""Unit and integration tests for Phase 8B: Document Heading and Header Intelligence."""

import os
from pathlib import Path
from unittest.mock import MagicMock
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont
import openpyxl

from ink2excel.core.table_detection import BoundingBox, CellInfo, TableLayout, TableDetector
from ink2excel.core.table_reconstruction import StructuredTable, TableReconstructionEngine
from ink2excel.core.document_layout import (
    DocumentHeading,
    DocumentFooter,
    StructuredDocument,
    DocumentLayoutAnalyzer,
    SemanticDocumentEngine,
    DATE_REGEX,
    TITLE_KEYWORDS,
    TOTAL_KEYWORDS,
)
from ink2excel.core.handwriting_recognition import RecognitionResult
from ink2excel.core.preprocessing import PreprocessingResult
from ink2excel.export.excel_generator import ExcelGenerator


@pytest.fixture
def sample_document_with_title_image(tmp_path: Path) -> Path:
    """
    Generate synthetic unruled document image matching the prompt example:
    Monthly Sales Report
    November 2026

    Product | Quantity | Amount
    Laptop  | 2        | 75000
    Mouse   | 5        | 1200
    Keyboard| 3        | 2500
    """
    width, height = 700, 450
    img = Image.new("L", (width, height), color=255)
    draw = ImageDraw.Draw(img)

    # 1. Title: "Monthly Sales Report" (large, centered)
    draw.rectangle([210, 30, 490, 65], fill=0)

    # 2. Subtitle: "November 2026" (centered)
    draw.rectangle([260, 85, 440, 115], fill=0)

    # 3. Table Column Headers: Product | Quantity | Amount (y=160)
    draw.rectangle([80, 160, 200, 190], fill=0)   # Product
    draw.rectangle([280, 160, 400, 190], fill=0)  # Quantity
    draw.rectangle([480, 160, 600, 190], fill=0)  # Amount

    # 4. Data Row 1: Laptop | 2 | 75000 (y=210)
    draw.rectangle([80, 210, 180, 240], fill=0)
    draw.rectangle([320, 210, 360, 240], fill=0)
    draw.rectangle([490, 210, 580, 240], fill=0)

    # 5. Data Row 2: Mouse | 5 | 1200 (y=260)
    draw.rectangle([80, 260, 170, 290], fill=0)
    draw.rectangle([320, 260, 360, 290], fill=0)
    draw.rectangle([490, 260, 570, 290], fill=0)

    # 6. Data Row 3: Keyboard | 3 | 2500 (y=310)
    draw.rectangle([80, 310, 195, 340], fill=0)
    draw.rectangle([320, 310, 360, 340], fill=0)
    draw.rectangle([490, 310, 570, 340], fill=0)

    file_path = tmp_path / "sales_report_unruled.png"
    img.save(file_path)
    return file_path


def test_date_and_keyword_regexes():
    """Verify semantic regexes accurately classify dates, titles, and totals."""
    assert DATE_REGEX.search("November 2026") is not None
    assert DATE_REGEX.search("15/03/2026") is not None
    assert DATE_REGEX.search("2026-11-22") is not None
    assert DATE_REGEX.search("Date: March 15, 2026") is not None
    assert DATE_REGEX.search("Product Name") is None

    assert any(kw in "Monthly Sales Report".lower() for kw in TITLE_KEYWORDS)
    assert any(kw in "Quarterly Expense Summary".lower() for kw in TITLE_KEYWORDS)
    assert any(kw in "Grand Total: $78,700".lower() for kw in TOTAL_KEYWORDS)
    assert any(kw in "Total Amount".lower() for kw in TOTAL_KEYWORDS)


def test_document_with_title_and_subtitle_unruled(sample_document_with_title_image: Path):
    """
    Test unruled document containing Title, Subtitle, and a 3-column table.
    Ensures title and subtitle do NOT accidentally become table rows.
    """
    img = Image.open(sample_document_with_title_image)
    arr = np.array(img)

    analyzer = DocumentLayoutAnalyzer()
    layout = analyzer.analyze_layout(arr, force_mode="unruled")

    # Document Layout assertions
    assert layout.title_box is not None
    assert layout.subtitle_box is not None
    assert layout.table_layout is not None
    assert layout.table_layout.num_cols == 3
    # Table should have 4 rows: 1 header row + 3 data rows
    assert layout.table_layout.num_rows == 4

    # Setup mock recognition service to return matching text for crops
    mock_rec = MagicMock()
    def mock_ocr(crop):
        h, w = crop.shape[:2]
        # Distinguish crops by width/height or position
        if w > 250 and h > 20:
            return RecognitionResult(text="Monthly Sales Report", confidence=0.98, is_empty=False, is_uncertain=False, raw_text="Monthly Sales Report")
        elif w > 150 and h > 20:
            return RecognitionResult(text="November 2026", confidence=0.95, is_empty=False, is_uncertain=False, raw_text="November 2026")
        elif w > 90:
            return RecognitionResult(text="Product", confidence=0.92, is_empty=False, is_uncertain=False, raw_text="Product")
        elif w < 60:
            return RecognitionResult(text="2", confidence=0.90, is_empty=False, is_uncertain=False, raw_text="2")
        else:
            return RecognitionResult(text="Laptop", confidence=0.91, is_empty=False, is_uncertain=False, raw_text="Laptop")

    mock_rec.recognize_crop.side_effect = mock_ocr

    prep_result = PreprocessingResult(
        original=arr,
        resized=arr,
        grayscale=arr,
        denoised=arr,
        enhanced=arr,
        binarized=arr,
        deskewed=arr,
        deskew_angle=0.0,
        scale_factor=1.0,
    )

    engine = SemanticDocumentEngine(layout_analyzer=analyzer, recognition_service=mock_rec)
    doc = engine.reconstruct_document(prep_result, force_mode="unruled")

    assert isinstance(doc, StructuredDocument)
    assert isinstance(doc, StructuredTable)  # backward compatible!
    assert doc.title is not None
    assert doc.title.text == "Monthly Sales Report"
    assert doc.subtitle is not None
    assert doc.subtitle.text == "November 2026"
    assert doc.num_rows == 4
    assert doc.num_cols == 3
    assert len(doc.table_headers) == 3
    assert len(doc.table_rows) == 3


def test_document_without_title_unruled():
    """
    Test Case 2: Document with NO title.
    Ensures that the first row of table headers is NOT falsely extracted as a title.
    """
    case2_path = Path("benchmark/dataset/case2_unruled_aligned/image.png")
    if not case2_path.exists():
        pytest.skip("Benchmark case 2 image not found")

    img = Image.open(case2_path)
    arr = np.array(img.convert("L"))

    analyzer = DocumentLayoutAnalyzer()
    layout = analyzer.analyze_layout(arr, force_mode="unruled")

    # In case2, all 4 rows have 4 aligned columns from row 0
    # There is NO single-line wide heading above the table
    assert layout.title_box is None
    assert layout.subtitle_box is None
    assert layout.table_layout is not None
    assert layout.table_layout.num_rows == 4
    assert layout.table_layout.num_cols == 4


def test_document_without_title_ruled():
    """
    Test Case 1: Clear ruled table with NO title above it.
    Ensures title remains None and table starts at row 0.
    """
    case1_path = Path("benchmark/dataset/case1_clear_ruled/image.png")
    if not case1_path.exists():
        pytest.skip("Benchmark case 1 image not found")

    img = Image.open(case1_path)
    arr = np.array(img.convert("L"))

    analyzer = DocumentLayoutAnalyzer()
    layout = analyzer.analyze_layout(arr, force_mode="ruled")

    assert layout.title_box is None
    assert layout.subtitle_box is None
    assert layout.table_layout is not None
    assert layout.table_layout.num_rows == 4
    assert layout.table_layout.num_cols == 4


def test_ruled_document_with_title_above_grid(tmp_path: Path):
    """
    Ruled document with explicit heading above the table grid:
    "Annual Procurement Summary"
    [3x3 Ruled Grid]
    """
    width, height = 600, 450
    img = Image.new("L", (width, height), color=255)
    draw = ImageDraw.Draw(img)

    # Title above table
    draw.rectangle([150, 25, 450, 60], fill=0)

    # Ruled Table Grid (y=100 to y=350, x=50 to x=550)
    # Outer box
    draw.rectangle([50, 100, 550, 350], outline=0, width=3)
    # Horizontal grid lines
    draw.line([50, 160, 550, 160], fill=0, width=2)
    draw.line([50, 220, 550, 220], fill=0, width=2)
    draw.line([50, 280, 550, 280], fill=0, width=2)
    # Vertical grid lines
    draw.line([215, 100, 215, 350], fill=0, width=2)
    draw.line([380, 100, 380, 350], fill=0, width=2)

    # Text inside cells
    draw.rectangle([70, 115, 180, 145], fill=0)  # Col 1 Header
    draw.rectangle([235, 115, 345, 145], fill=0) # Col 2 Header
    draw.rectangle([400, 115, 510, 145], fill=0) # Col 3 Header

    arr = np.array(img)
    analyzer = DocumentLayoutAnalyzer()
    layout = analyzer.analyze_layout(arr, force_mode="ruled")

    assert layout.title_box is not None
    assert layout.table_layout is not None
    assert layout.table_layout.num_rows >= 3
    assert layout.table_layout.num_cols == 3


def test_heading_resembling_column_headers(tmp_path: Path):
    """
    Test when a heading contains words resembling column headers:
    "Product, Quantity and Amount Overview" (single continuous span)
    followed by table columns: Product | Quantity | Amount
    """
    width, height = 700, 400
    img = Image.new("L", (width, height), color=255)
    draw = ImageDraw.Draw(img)

    # Wide continuous title across page
    draw.rectangle([120, 30, 580, 65], fill=0)

    # 3 distinct column blocks (Headers)
    draw.rectangle([80, 140, 200, 175], fill=0)
    draw.rectangle([280, 140, 400, 175], fill=0)
    draw.rectangle([480, 140, 600, 175], fill=0)

    # 3 distinct column blocks (Data row 1)
    draw.rectangle([80, 200, 200, 235], fill=0)
    draw.rectangle([280, 200, 400, 235], fill=0)
    draw.rectangle([480, 200, 600, 235], fill=0)

    # 3 distinct column blocks (Data row 2)
    draw.rectangle([80, 260, 200, 295], fill=0)
    draw.rectangle([280, 260, 400, 295], fill=0)
    draw.rectangle([480, 260, 600, 295], fill=0)

    arr = np.array(img)
    analyzer = DocumentLayoutAnalyzer()
    layout = analyzer.analyze_layout(arr, force_mode="unruled")

    assert layout.title_box is not None
    assert layout.table_layout.num_rows == 3  # 1 header + 2 data rows
    assert layout.table_layout.num_cols == 3


def test_excel_export_with_title_subtitle_and_totals(tmp_path: Path):
    """
    Verify genuine OpenPyXL Excel output formatting with:
    - Row 1: Title (14pt Bold Navy)
    - Row 2: Subtitle (10pt Italic Gray)
    - Row 3: Blank separator
    - Row 4+: Table Headers with auto-filter and freeze pane
    - Bottom: Total with accounting double underline
    """
    headers = ["Item", "Qty", "Price", "Total"]
    data = [
        ["Pencil", "20", "1.50", "30.00"],
        ["Notebook", "5", "4.00", "20.00"],
    ]
    all_grid = [headers] + data

    cells = []
    for r_idx, row in enumerate(all_grid):
        row_cells = []
        for c_idx, val in enumerate(row):
            row_cells.append(
                CellInfo(
                    row_idx=r_idx,
                    col_idx=c_idx,
                    bbox=BoundingBox(c_idx * 50, r_idx * 30, 45, 25),
                    text=val,
                    confidence=0.95,
                )
            )
        cells.append(row_cells)

    table = StructuredTable(num_rows=3, num_cols=4, mode="ruled", cells=cells)
    doc = StructuredDocument(
        title=DocumentHeading(text="Monthly Office Supplies", level="title"),
        subtitle=DocumentHeading(text="November 2026", level="date"),
        table=table,
        footer=DocumentFooter(text="Total: $50.00", category="total"),
        notes=[DocumentFooter(text="* Verified by procurement", category="note")],
    )

    gen = ExcelGenerator(output_dir=tmp_path)
    out_file = gen.generate_excel(doc, base_name="test_doc")

    assert out_file.exists()

    # Re-open with openpyxl to inspect cells and formatting
    wb = openpyxl.load_workbook(out_file)
    ws = wb.active

    # Row 1: Title
    cell_a1 = ws["A1"]
    assert cell_a1.value == "Monthly Sales" or "Monthly Office Supplies" in str(cell_a1.value)
    assert cell_a1.font.bold is True
    assert cell_a1.font.size == 14
    assert cell_a1.font.color.rgb == "001E3A8A" or cell_a1.font.color.rgb == "1E3A8A"

    # Row 2: Subtitle
    cell_a2 = ws["A2"]
    assert "November 2026" in str(cell_a2.value)
    assert cell_a2.font.italic is True

    # Row 3: Blank separator
    assert ws["A3"].value is None

    # Row 4: Column Header (Item, Qty, Price, Total)
    assert ws["A4"].value == "Item"
    assert ws["B4"].value == "Qty"
    assert ws["C4"].value == "Price"
    assert ws["D4"].value == "Total"
    assert ws["A4"].font.bold is True
    assert ws["A4"].fill.start_color.rgb == "00F1F5F9" or ws["A4"].fill.start_color.rgb == "F1F5F9"

    # Freeze pane is set to A5 (first data row after header)
    assert ws.freeze_panes == "A5"

    # Auto-filter is set across table range A4:D6
    assert ws.auto_filter.ref == "A4:D6"

    # Data rows preserved
    assert ws["A5"].value == "Pencil"
    assert ws["B5"].value == 20  # sanitized to integer

    # Total row at bottom
    cell_total = ws["A7"]
    assert "Total: $50.00" in str(cell_total.value)
    assert cell_total.font.bold is True
    assert cell_total.border.bottom.style == "double"

    # Note row
    cell_note = ws["A9"]
    assert "Verified by procurement" in str(cell_note.value)
    assert cell_note.font.italic is True


def test_excel_export_without_title_backward_compatibility(tmp_path: Path):
    """
    Verify that an exported document or table WITHOUT title starts at Row 1,
    freezes at A2, and auto-filters at A1:D3 (no regressions).
    """
    grid = [
        ["Name", "Role", "Dept"],
        ["Alice", "Lead", "Dev"],
        ["Bob", "Manager", "Sales"],
    ]
    gen = ExcelGenerator(output_dir=tmp_path)
    out_file = gen.generate_excel(grid, base_name="test_notitle")

    wb = openpyxl.load_workbook(out_file)
    ws = wb.active

    assert ws["A1"].value == "Name"
    assert ws["A1"].font.bold is True
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:C3"
    assert ws["A2"].value == "Alice"


def test_uncertain_heading_marking():
    """Verify uncertain headings are flagged and not fabricated."""
    heading = DocumentHeading(
        text="Partially Smudged Title",
        level="title",
        confidence=0.45,
        is_uncertain=True,
    )
    doc = StructuredDocument(
        title=heading,
        table=StructuredTable(num_rows=1, num_cols=1, mode="ruled", cells=[[]]),
    )

    assert doc.title.is_uncertain is True
    assert heading in doc.all_uncertain
