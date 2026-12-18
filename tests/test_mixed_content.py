"""Unit tests for Phase 8D: Mixed-Content Recognition and Contextual Validation."""

import pytest
from ink2excel.core.table_detection import BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.mixed_content import (
    ColumnSemanticType,
    ContextualTableValidator,
    parse_and_validate_date,
    parse_and_validate_amount,
    parse_and_validate_quantity,
    parse_and_validate_status,
    parse_and_validate_identifier,
)


def test_parse_and_validate_date_standard():
    """Test standard date formats and space normalization."""
    # DD/MM/YYYY
    r1 = parse_and_validate_date("15/03/2026", column_is_date=True)
    assert r1.is_valid is True
    assert r1.cleaned_text == "15/03/2026"
    assert r1.semantic_type == ColumnSemanticType.DATE
    assert r1.is_uncertain is False

    # DD-MM-YYYY
    r2 = parse_and_validate_date("22-03-2026", column_is_date=True)
    assert r2.is_valid is True
    assert r2.cleaned_text == "22-03-2026"

    # Spaced date: "05 / 04 / 2026" -> "05/04/2026"
    r3 = parse_and_validate_date("05 / 04 / 2026", column_is_date=True)
    assert r3.is_valid is True
    assert r3.cleaned_text == "05/04/2026"

    # Preserves leading zeros
    assert r3.cleaned_text.startswith("05")


def test_parse_and_validate_date_ocr_slash_recovery():
    """
    Test recovery of OCR slash substitution ('1' or 'l') in known Date column
    when calendar plausibility strictly holds.
    """
    # TrOCR output on '15/03/2026' is often '1510312026'
    r1 = parse_and_validate_date("1510312026", column_is_date=True)
    assert r1.is_valid is True
    assert r1.cleaned_text == "15/03/2026"

    # '0510412026' -> '05/04/2026'
    r2 = parse_and_validate_date("0510412026", column_is_date=True)
    assert r2.is_valid is True
    assert r2.cleaned_text == "05/04/2026"

    # '1810412026' -> '18/04/2026'
    r3 = parse_and_validate_date("1810412026", column_is_date=True)
    assert r3.is_valid is True
    assert r3.cleaned_text == "18/04/2026"


def test_parse_and_validate_date_invalid_flagging():
    """Test that invalid calendar dates are flagged for review rather than guessed."""
    # Month 13 is invalid
    r1 = parse_and_validate_date("15/13/2026", column_is_date=True)
    assert r1.is_valid is False
    assert r1.is_uncertain is True
    assert r1.warning_message is not None

    # Day 32 is invalid
    r2 = parse_and_validate_date("32/01/2026", column_is_date=True)
    assert r2.is_valid is False
    assert r2.is_uncertain is True

    # Completely non-date string in date column
    r3 = parse_and_validate_date("NotADate", column_is_date=True)
    assert r3.is_valid is False
    assert r3.is_uncertain is True


def test_parse_and_validate_amount_and_decimals():
    """
    Test currency amounts and decimals.
    Decimal points must never be removed, and trailing zeros must be preserved.
    """
    # Currency with decimal
    r1 = parse_and_validate_amount("$1250.50", column_is_amount=True)
    assert r1.is_valid is True
    assert r1.cleaned_text == "$1250.50"
    assert r1.semantic_type == ColumnSemanticType.AMOUNT

    # Currency with trailing zeros
    r2 = parse_and_validate_amount("$450.00", column_is_amount=True)
    assert r2.is_valid is True
    assert r2.cleaned_text == "$450.00"
    assert r2.cleaned_text.endswith(".00")

    # Spaced currency "$ 89.99" -> "$89.99"
    r3 = parse_and_validate_amount("$ 89.99", column_is_amount=True)
    assert r3.is_valid is True
    assert r3.cleaned_text == "$89.99"

    # Plain decimals (Tax column)
    r4 = parse_and_validate_amount("125.05", column_is_amount=True)
    assert r4.is_valid is True
    assert r4.cleaned_text == "125.05"

    r5 = parse_and_validate_amount("45.00", column_is_amount=True)
    assert r5.is_valid is True
    assert r5.cleaned_text == "45.00"

    # Space after dot: "32. 208" -> "32.208"
    r6 = parse_and_validate_amount("32. 208", column_is_amount=True)
    assert r6.is_valid is True
    assert r6.cleaned_text == "32.208"

    # OCR 'S' as '$': 'S1250.50' -> '$1250.50'
    r7 = parse_and_validate_amount("S1250.50", column_is_amount=True)
    assert r7.is_valid is True
    assert r7.cleaned_text == "$1250.50"


def test_parse_and_validate_amount_invalid():
    """Test that malformed amounts are flagged for review."""
    r1 = parse_and_validate_amount("Invalid$$", column_is_amount=True)
    assert r1.is_valid is False
    assert r1.is_uncertain is True
    assert r1.warning_message is not None


def test_parse_and_validate_quantity():
    """Test integer and decimal quantity values."""
    # Integer
    r1 = parse_and_validate_quantity("20", column_is_quantity=True)
    assert r1.is_valid is True
    assert r1.cleaned_text == "20"
    assert r1.semantic_type == ColumnSemanticType.QUANTITY

    # Decimal count
    r2 = parse_and_validate_quantity("1.5", column_is_quantity=True)
    assert r2.is_valid is True
    assert r2.cleaned_text == "1.5"

    # Invalid quantity (e.g. text or currency)
    r3 = parse_and_validate_quantity("$25.00", column_is_quantity=True)
    assert r3.is_valid is False
    assert r3.is_uncertain is True


def test_parse_and_validate_status():
    """Test status labels and canonical normalization."""
    # Canonical matches
    assert parse_and_validate_status("Paid").cleaned_text == "Paid"
    assert parse_and_validate_status("paid").cleaned_text == "Paid"
    assert parse_and_validate_status("pending").cleaned_text == "Pending"
    assert parse_and_validate_status("APPROVED").cleaned_text == "Approved"

    # 1-char edit distance typo correction in status column
    r_typo1 = parse_and_validate_status("Pendin", column_is_status=True)
    assert r_typo1.is_valid is True
    assert r_typo1.cleaned_text == "Pending"

    r_typo2 = parse_and_validate_status("Aproved", column_is_status=True)
    assert r_typo2.is_valid is True
    assert r_typo2.cleaned_text == "Approved"

    # Completely unrecognized status
    r_bad = parse_and_validate_status("RandomStatusXYZ", column_is_status=True)
    assert r_bad.is_valid is False
    assert r_bad.is_uncertain is True


def test_parse_and_validate_identifier_leading_zeros():
    """Test that leading zeros are preserved on IDs and codes."""
    r1 = parse_and_validate_identifier("00123", column_is_id=True)
    assert r1.cleaned_text == "00123"
    assert r1.semantic_type == ColumnSemanticType.IDENTIFIER

    r2 = parse_and_validate_identifier("0401", column_is_id=True)
    assert r2.cleaned_text == "0401"

    r3 = parse_and_validate_identifier("HW-101", column_is_id=True)
    assert r3.cleaned_text == "HW-101"


def test_column_type_inference():
    """Test column semantic type detection from headers and value distributions."""
    # From headers
    assert ContextualTableValidator.infer_column_type("Date", []) == ColumnSemanticType.DATE
    assert ContextualTableValidator.infer_column_type("Invoice Date", []) == ColumnSemanticType.DATE
    assert ContextualTableValidator.infer_column_type("Amount", []) == ColumnSemanticType.AMOUNT
    assert ContextualTableValidator.infer_column_type("Unit Price", []) == ColumnSemanticType.AMOUNT
    assert ContextualTableValidator.infer_column_type("Tax", []) == ColumnSemanticType.AMOUNT
    assert ContextualTableValidator.infer_column_type("Qty", []) == ColumnSemanticType.QUANTITY
    assert ContextualTableValidator.infer_column_type("Status", []) == ColumnSemanticType.STATUS
    assert ContextualTableValidator.infer_column_type("Code", []) == ColumnSemanticType.IDENTIFIER
    assert ContextualTableValidator.infer_column_type("Description", []) == ColumnSemanticType.TEXT

    # Mixed text and numbers must remain TEXT, not numeric
    assert ContextualTableValidator.infer_column_type("Notes", ["10 apples", "Meeting at 2pm", "Model 42"]) == ColumnSemanticType.TEXT

    # Generic header "Col 1" with Date values
    assert ContextualTableValidator.infer_column_type("Col 1", ["15/03/2026", "22/03/2026", "05/04/2026"]) == ColumnSemanticType.DATE

    # Generic header "Col 2" with Currency values
    assert ContextualTableValidator.infer_column_type("Col 2", ["$1250.50", "$450.00", "$89.99"]) == ColumnSemanticType.AMOUNT


def test_contextual_table_validation_pipeline():
    """Test end-to-end table validation on a complete 5x5 financial records matrix."""
    headers = [
        CellInfo(0, 0, BoundingBox(50, 50, 100, 30), text="Date"),
        CellInfo(0, 1, BoundingBox(160, 50, 100, 30), text="Description"),
        CellInfo(0, 2, BoundingBox(270, 50, 100, 30), text="Amount"),
        CellInfo(0, 3, BoundingBox(380, 50, 100, 30), text="Tax"),
        CellInfo(0, 4, BoundingBox(490, 50, 100, 30), text="Status"),
    ]

    row1 = [
        # Date with slash transcribed as '1'
        CellInfo(1, 0, BoundingBox(50, 90, 100, 30), text="1510312026"),
        CellInfo(1, 1, BoundingBox(160, 90, 100, 30), text="Consulting"),
        # Amount with 'S' as '$'
        CellInfo(1, 2, BoundingBox(270, 90, 100, 30), text="S1250.50"),
        CellInfo(1, 3, BoundingBox(380, 90, 100, 30), text="125.05"),
        CellInfo(1, 4, BoundingBox(490, 90, 100, 30), text="paid"),
    ]

    row2 = [
        CellInfo(2, 0, BoundingBox(50, 130, 100, 30), text="2210312026"),
        CellInfo(2, 1, BoundingBox(160, 130, 100, 30), text="Hardware"),
        CellInfo(2, 2, BoundingBox(270, 130, 100, 30), text="$450.00"),
        CellInfo(2, 3, BoundingBox(380, 130, 100, 30), text="45.00"),
        # Typo in status
        CellInfo(2, 4, BoundingBox(490, 130, 100, 30), text="Pendin"),
    ]

    row3 = [
        # Invalid date
        CellInfo(3, 0, BoundingBox(50, 170, 100, 30), text="99/99/2026"),
        CellInfo(3, 1, BoundingBox(160, 170, 100, 30), text="Software"),
        CellInfo(3, 2, BoundingBox(270, 170, 100, 30), text="$89.99"),
        CellInfo(3, 3, BoundingBox(380, 170, 100, 30), text="9.00"),
        CellInfo(3, 4, BoundingBox(490, 170, 100, 30), text="Paid"),
    ]

    table = StructuredTable(
        num_rows=4,
        num_cols=5,
        mode="ruled",
        cells=[headers, row1, row2, row3],
    )

    report = ContextualTableValidator.validate_table(table)

    assert report["num_rows"] == 4
    assert report["num_cols"] == 5
    assert report["column_types"] == ["date", "text", "amount", "amount", "status"]

    # Row 1 validations
    assert table.cells[1][0].text == "15/03/2026"
    assert table.cells[1][0].is_uncertain is False
    assert table.cells[1][2].text == "$1250.50"
    assert table.cells[1][4].text == "Paid"

    # Row 2 validations
    assert table.cells[2][0].text == "22/03/2026"
    assert table.cells[2][4].text == "Pending"

    # Row 3 invalid date was flagged for review
    assert table.cells[3][0].is_uncertain is True
    assert "out of calendar range" in table.cells[3][0].validation_warning.lower()
