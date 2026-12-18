"""Unit tests for Phase 8F: Context-Aware OCR Correction Engine."""

import numpy as np
import pytest

from ink2excel.core.table_detection import BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.mixed_content import ColumnSemanticType
from ink2excel.core.ocr_correction import (
    ContextAwareCorrectionEngine,
    CorrectionCandidate,
    AUTO_ACCEPT_THRESHOLD,
    SUGGESTION_THRESHOLD,
)


def test_status_correction_glyph_typos():
    """Verify targeted glyph typo corrections in Status column."""
    # Pald -> Paid (l -> i)
    cands1 = ContextAwareCorrectionEngine.generate_status_candidates("Pald")
    assert len(cands1) > 0
    best1 = cands1[0]
    assert best1.candidate_text == "Paid"
    assert best1.confidence >= AUTO_ACCEPT_THRESHOLD
    assert best1.is_auto_accepted is True

    # Pend1ng -> Pending (1 -> i)
    cands2 = ContextAwareCorrectionEngine.generate_status_candidates("Pend1ng")
    assert len(cands2) > 0
    assert cands2[0].candidate_text == "Pending"
    assert cands2[0].is_auto_accepted is True

    # Appr0ved -> Approved (0 -> o)
    cands3 = ContextAwareCorrectionEngine.generate_status_candidates("Appr0ved")
    assert len(cands3) > 0
    assert cands3[0].candidate_text == "Approved"
    assert cands3[0].is_auto_accepted is True


def test_numeric_correction_letters_in_numbers():
    """Verify confusable letter replacements in numeric / quantity columns."""
    # 1O0 -> 100 (O -> 0)
    cands1 = ContextAwareCorrectionEngine.generate_quantity_candidates("1O0")
    assert len(cands1) > 0
    assert cands1[0].candidate_text == "100"
    assert cands1[0].is_auto_accepted is True

    # l5 -> 15 (l -> 1)
    cands2 = ContextAwareCorrectionEngine.generate_quantity_candidates("l5")
    assert len(cands2) > 0
    assert cands2[0].candidate_text == "15"

    # 2S -> 25 (S -> 5)
    cands3 = ContextAwareCorrectionEngine.generate_quantity_candidates("2S")
    assert len(cands3) > 0
    assert cands3[0].candidate_text == "25"


def test_date_correction_slash_recovery_and_letters():
    """Verify date slash recovery from '1' and letters in date positions."""
    # Slashes misrecognized as '1' e.g. '1510312026' -> '15/03/2026'
    cands1 = ContextAwareCorrectionEngine.generate_date_candidates("1510312026")
    assert len(cands1) > 0
    assert cands1[0].candidate_text == "15/03/2026"
    assert cands1[0].is_auto_accepted is True

    # '2210312026' -> '22/03/2026'
    cands2 = ContextAwareCorrectionEngine.generate_date_candidates("2210312026")
    assert len(cands2) > 0
    assert cands2[0].candidate_text == "22/03/2026"

    # '2O/11/2026' -> '20/11/2026'
    cands3 = ContextAwareCorrectionEngine.generate_date_candidates("2O/11/2026")
    assert len(cands3) > 0
    assert cands3[0].candidate_text == "20/11/2026"

    # '1S/04/2026' -> '15/04/2026'
    cands4 = ContextAwareCorrectionEngine.generate_date_candidates("1S/04/2026")
    assert len(cands4) > 0
    assert cands4[0].candidate_text == "15/04/2026"


def test_amount_correction_currency_symbol():
    """Verify currency symbol recovery (5 -> $) and decimal cleaning in Amount column."""
    col_vals = ["$1250.50", "$450.00", "$89.99"]

    # '51250.50' with leading 5 confused with '$'
    cands1 = ContextAwareCorrectionEngine.generate_amount_candidates("51250.50", column_values=col_vals)
    assert len(cands1) > 0
    assert cands1[0].candidate_text == "$1250.50"
    assert cands1[0].is_auto_accepted is True

    # '589.99' -> '$89.99'
    cands2 = ContextAwareCorrectionEngine.generate_amount_candidates("589.99", column_values=col_vals)
    assert len(cands2) > 0
    assert cands2[0].candidate_text == "$89.99"

    # '1450,000' -> '$450.00'
    cands3 = ContextAwareCorrectionEngine.generate_amount_candidates("1450,000", column_values=col_vals)
    assert len(cands3) > 0
    assert cands3[0].candidate_text == "$450.00"

    # '32. 208' -> space inside decimal
    cands4 = ContextAwareCorrectionEngine.generate_amount_candidates("32. 208", column_values=col_vals)
    assert len(cands4) > 0
    assert cands4[0].candidate_text == "32.208"


def test_identifier_suggestions_and_safety():
    """Verify suggestions in identifier columns are flagged for review and never auto-corrupted."""
    col_vals = ["00481", "01045", "00923"]

    # 1. Serial length anomaly: '000923' in 5-digit serial column
    cands_serial = ContextAwareCorrectionEngine.generate_identifier_candidates("000923", column_values=col_vals)
    assert len(cands_serial) > 0
    sugg = cands_serial[0]
    assert sugg.candidate_text == "00923"
    assert sugg.is_auto_accepted is False
    assert sugg.is_uncertain is True  # Must be flagged for human review!

    # 2. Batch pattern anomaly: 'lotz' in 'Lot <num>' column
    lot_vals = ["Lot 12", "Lot 07", "Lot 3"]
    cands_lot = ContextAwareCorrectionEngine.generate_identifier_candidates("lotz", column_values=lot_vals)
    assert len(cands_lot) > 0
    assert cands_lot[0].candidate_text == "Lot 3"
    assert cands_lot[0].is_uncertain is True

    # 3. Alphanumeric code context: '27-Delta' -> 'Z7-Delta'
    code_vals = ["SKU-902B", "A14-X9", "Z7-Delta"]
    cands_code = ContextAwareCorrectionEngine.generate_identifier_candidates("27-Delta", column_values=code_vals)
    assert len(cands_code) > 0
    assert cands_code[0].candidate_text == "Z7-Delta"
    assert cands_code[0].is_uncertain is True


def test_safety_preserves_names_and_empty_cells():
    """Verify names, standard text, and empty cells are never modified or fabricated."""
    cell_name = CellInfo(1, 0, BoundingBox(0, 0, 10, 10), text="Alice", original_text="Alice")
    res_name = ContextAwareCorrectionEngine.correct_cell(
        cell=cell_name,
        column_name="Name",
        column_type=ColumnSemanticType.TEXT,
        column_values=["Alice", "Bob", "Charlie"],
    )
    # Name must remain untouched
    assert res_name.final_text == "Alice"
    assert cell_name.text == "Alice"
    assert cell_name.original_text == "Alice"

    # Empty cell must never be filled
    cell_empty = CellInfo(2, 0, BoundingBox(0, 0, 10, 10), text="", is_empty=True)
    res_empty = ContextAwareCorrectionEngine.correct_cell(
        cell=cell_empty,
        column_name="Amount",
        column_type=ColumnSemanticType.AMOUNT,
        column_values=["$100.00", "$200.00"],
    )
    assert res_empty.final_text == ""
    assert cell_empty.text == ""


def test_full_table_context_aware_correction_pipeline():
    """Verify table-level correction on mixed-content grid."""
    cells = [
        [
            CellInfo(0, 0, BoundingBox(0, 0, 10, 10), text="Date"),
            CellInfo(0, 1, BoundingBox(0, 0, 10, 10), text="Amount"),
            CellInfo(0, 2, BoundingBox(0, 0, 10, 10), text="Status"),
        ],
        [
            CellInfo(1, 0, BoundingBox(0, 10, 10, 10), text="1510312026", confidence=0.88),  # Slash recovery
            CellInfo(1, 1, BoundingBox(0, 10, 10, 10), text="51250.50", confidence=0.87),   # Leading 5 -> $
            CellInfo(1, 2, BoundingBox(0, 10, 10, 10), text="Pald", confidence=0.85),        # Pald -> Paid
        ],
        [
            CellInfo(2, 0, BoundingBox(0, 20, 10, 10), text="22/03/2026", confidence=0.98),
            CellInfo(2, 1, BoundingBox(0, 20, 10, 10), text="$450.00", confidence=0.96),
            CellInfo(2, 2, BoundingBox(0, 20, 10, 10), text="Pending", confidence=0.95),
        ],
    ]
    table = StructuredTable(num_rows=3, num_cols=3, mode="ruled", cells=cells)

    report = ContextAwareCorrectionEngine.correct_table(table)
    assert report["auto_accepted_corrections"] >= 2

    # Row 1 cell checks:
    c_date = table.cells[1][0]
    assert c_date.text == "15/03/2026"
    assert c_date.original_text == "1510312026"
    assert c_date.corrected_text == "15/03/2026"
    assert "date slashes" in c_date.correction_reason

    c_amount = table.cells[1][1]
    assert c_amount.text == "51250.50"
    assert c_amount.original_text == "51250.50"
    assert c_amount.suggested_correction == "$1250.50"
    assert c_amount.is_uncertain and not c_amount.corrected_text

    c_status = table.cells[1][2]
    assert c_status.text == "Paid"
    assert c_status.original_text == "Pald"
    assert c_status.corrected_text == "Paid"
