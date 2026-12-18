"""Tests for OpenPyXL Excel spreadsheet generation."""

import pytest
from pathlib import Path
import openpyxl

from ink2excel.core.table_detection import BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.export.excel_generator import (
    ExcelGenerator,
    get_unique_output_path,
    sanitize_cell_value,
    COLOR_UNCERTAIN_BG,
)


@pytest.fixture
def sample_table_data():
    """Create sample 2D data with IDs, numbers, and leading zeros."""
    return [
        ["ID", "Phone", "Quantity", "Price", "Notes"],
        ["001", "0987654321", "5", "19.99", "Special order"],
        ["002", "0123456789", "120", "5.00", "Paid in full"],
        ["003", "", "0", "0.00", "Pending review"],
    ]


@pytest.fixture
def sample_structured_table():
    """Create a StructuredTable with an uncertain cell."""
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 50, 20), text="Employee"),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(50, 0, 50, 20), text="Hours"),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(0, 20, 50, 20), text="Bob"),
            CellInfo(
                row_idx=1,
                col_idx=1,
                bbox=BoundingBox(50, 20, 50, 20),
                text="40",
                confidence=0.45,
                is_uncertain=True,
            ),
        ],
    ]
    return StructuredTable(num_rows=2, num_cols=2, mode="ruled", cells=cells)


def test_sanitize_cell_value_leading_zeros():
    # Leading zeros in numbers must stay text strings
    val, num_format = sanitize_cell_value("01234")
    assert isinstance(val, str)
    assert val == "01234"
    assert num_format == "@"

    val_zero, _ = sanitize_cell_value("007")
    assert isinstance(val_zero, str)
    assert val_zero == "007"


def test_sanitize_cell_value_pure_numbers():
    val_int, fmt_int = sanitize_cell_value("42")
    assert isinstance(val_int, int)
    assert val_int == 42
    assert fmt_int == "#,##0"

    val_float, fmt_float = sanitize_cell_value("12.50")
    assert isinstance(val_float, float)
    assert val_float == 12.5
    assert fmt_float == "#,##0.00"


def test_sanitize_cell_value_ids_and_blanks():
    # Codes with hyphens or letters
    val_code, _ = sanitize_cell_value("EMP-2026")
    assert val_code == "EMP-2026"

    # Empty
    val_empty, _ = sanitize_cell_value("")
    assert val_empty == ""


def test_unique_filename_generation(tmp_path: Path):
    path1 = get_unique_output_path(base_name="receipt", output_dir=tmp_path)
    path1.touch()

    path2 = get_unique_output_path(base_name="receipt", output_dir=tmp_path)
    assert path1 != path2
    assert "_1" in path2.name


def test_generate_excel_and_reopen_verification(tmp_path: Path, sample_table_data):
    generator = ExcelGenerator(output_dir=tmp_path)
    out_file = generator.generate_excel(sample_table_data, base_name="test_export")

    assert out_file.exists()
    assert out_file.suffix == ".xlsx"

    # Reopen workbook programmatically with openpyxl to verify contents
    wb = openpyxl.load_workbook(out_file)
    ws = wb.active

    assert ws.title == "Extracted Table"
    assert ws.max_row == 4
    assert ws.max_column == 5

    # Check Header formatting
    header_cell = ws.cell(row=1, column=1)
    assert header_cell.value == "ID"
    assert header_cell.font.bold is True
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref == "A1:E4"

    # Verify ID leading zero was strictly preserved as text
    id_cell = ws.cell(row=2, column=1)
    assert id_cell.value == "001"
    assert isinstance(id_cell.value, str)

    # Verify Phone leading zero was strictly preserved as text
    phone_cell = ws.cell(row=2, column=2)
    assert phone_cell.value == "0987654321"
    assert isinstance(phone_cell.value, str)

    # Verify numeric integer
    qty_cell = ws.cell(row=2, column=3)
    assert qty_cell.value == 5
    assert isinstance(qty_cell.value, int)

    # Verify blank cell
    blank_cell = ws.cell(row=4, column=2)
    assert blank_cell.value is None

    # Check auto-adjusted column widths
    for col in ["A", "B", "C", "D", "E"]:
        assert ws.column_dimensions[col].width >= 12


def test_overwrite_protection(tmp_path: Path, sample_table_data):
    generator = ExcelGenerator(output_dir=tmp_path)
    fixed_path = tmp_path / "protected_table.xlsx"

    # First write
    generator.generate_excel(sample_table_data, output_file_path=fixed_path)
    assert fixed_path.exists()

    # Second write to same explicit path must raise FileExistsError
    with pytest.raises(FileExistsError) as exc_info:
        generator.generate_excel(sample_table_data, output_file_path=fixed_path)
    assert "Refusing to overwrite" in str(exc_info.value)


def test_structured_table_uncertain_cell_highlighting(tmp_path: Path, sample_structured_table):
    generator = ExcelGenerator(output_dir=tmp_path)
    out_file = generator.generate_excel(sample_structured_table, base_name="review_table")

    wb = openpyxl.load_workbook(out_file)
    ws = wb.active

    # Check uncertain cell at Row 2, Col 2 ("40")
    uncertain_cell = ws.cell(row=2, column=2)
    assert uncertain_cell.value == 40
    assert uncertain_cell.fill.start_color.rgb.endswith(COLOR_UNCERTAIN_BG)
