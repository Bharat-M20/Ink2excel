"""Unit tests for Phase 8E: Robust Handwriting Recognition.

Tests:
- Border remnant removal along cell boundaries.
- Tight ink cropping with stroke upscaling and margin padding.
- Contrast and unsharp sharpening for faint cursive writing.
- Serial length anomaly detection in identifier columns.
- Batch format anomaly detection (e.g. Lot <num> vs lotz).
- Alphanumeric code marginal confidence review flagging.
- Raw original crop preservation on CellInfo.
"""

import numpy as np
import pytest
from ink2excel.core.table_detection import BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.mixed_content import ContextualTableValidator, ColumnSemanticType
from ink2excel.core.preprocessing import (
    remove_border_remnants,
    crop_cell_ink_robust,
    enhance_crop_contrast_sharpen,
)


def test_remove_border_remnants():
    """Verify that perimeter grid line remnants are suppressed."""
    # Create 80x80 white image with a dark horizontal line along top 3 rows
    crop = np.full((80, 80), 250, dtype=np.uint8)
    crop[:4, :] = 30  # Dark top grid line remnant

    cleaned = remove_border_remnants(crop, border_margin=5)
    # The top perimeter should now match background (~250), not dark line (~30)
    assert np.mean(cleaned[:4, :]) > 200


def test_crop_cell_ink_robust_padding_and_upscale():
    """Verify tight ink cropping, resolution enhancement (<56px), and background padding."""
    # Create white canvas 100x150 with a small 20x40 ink patch in center
    canvas = np.full((100, 150), 255, dtype=np.uint8)
    canvas[40:60, 50:90] = 20  # small ink: h=20, w=40

    robust_crop = crop_cell_ink_robust(canvas, padding=14, min_height=56)
    # Height was 20 (< 56) -> scaled up by at least 56/20 = 2.8x, plus 2*14 = 28px padding
    assert robust_crop.shape[0] >= 56 + 28
    assert robust_crop.shape[1] >= int(40 * 2.8) + 28


def test_enhance_crop_contrast_sharpen():
    """Verify contrast enhancement and unsharp masking produce valid output."""
    img = np.full((50, 80, 3), 180, dtype=np.uint8)
    # Add faint cursive stroke
    img[20:30, 20:60] = 140

    enhanced = enhance_crop_contrast_sharpen(img)
    assert enhanced.shape == img.shape
    assert enhanced.dtype == np.uint8


def test_serial_length_anomaly_flagging():
    """Verify that a 6-digit entry in a 5-digit serial column is flagged as uncertain."""
    cells = [
        [
            CellInfo(0, 0, BoundingBox(0, 0, 10, 10), text="Serial"),
        ],
        [
            CellInfo(1, 0, BoundingBox(0, 10, 10, 10), text="00481", confidence=0.98),
        ],
        [
            CellInfo(2, 0, BoundingBox(0, 20, 10, 10), text="000923", confidence=0.88),  # 6 digits (anomaly!)
        ],
        [
            CellInfo(3, 0, BoundingBox(0, 30, 10, 10), text="01045", confidence=0.97),
        ],
    ]
    table = StructuredTable(num_rows=4, num_cols=1, mode="ruled", cells=cells)
    report = ContextualTableValidator.validate_table(table)

    # Anomaly cell (row 2) must be flagged for review
    cell_anomaly = table.cells[2][0]
    assert cell_anomaly.is_uncertain is True
    assert "Serial length anomaly" in cell_anomaly.validation_warning
    assert "000923" in cell_anomaly.validation_warning

    # Normal cells (rows 1 and 3) must remain valid
    assert table.cells[1][0].is_uncertain is False
    assert table.cells[3][0].is_uncertain is False


def test_batch_format_anomaly_flagging():
    """Verify that non-numeric batch entries (e.g. 'lotz', 'lotor') are flagged."""
    cells = [
        [
            CellInfo(0, 0, BoundingBox(0, 0, 10, 10), text="Batch"),
        ],
        [
            CellInfo(1, 0, BoundingBox(0, 10, 10, 10), text="Lot 12", confidence=0.96),
        ],
        [
            CellInfo(2, 0, BoundingBox(0, 20, 10, 10), text="Lot 07", confidence=0.95),
        ],
        [
            CellInfo(3, 0, BoundingBox(0, 30, 10, 10), text="lotz", confidence=0.94),  # 'lotz' instead of 'Lot <num>'
        ],
    ]
    table = StructuredTable(num_rows=4, num_cols=1, mode="ruled", cells=cells)
    report = ContextualTableValidator.validate_table(table)

    # Anomaly cell (row 3) must be flagged for review
    cell_anomaly = table.cells[3][0]
    assert cell_anomaly.is_uncertain is True
    assert "Batch format anomaly" in cell_anomaly.validation_warning


def test_alphanumeric_code_marginal_confidence_flagging():
    """Verify that alphanumeric codes with marginal confidence (< 0.88) are flagged."""
    cells = [
        [
            CellInfo(0, 0, BoundingBox(0, 0, 10, 10), text="Code"),
        ],
        [
            CellInfo(1, 0, BoundingBox(0, 10, 10, 10), text="SKU-902B", confidence=0.95),
        ],
        [
            CellInfo(2, 0, BoundingBox(0, 20, 10, 10), text="a14-xx9", confidence=0.74),  # marginal confidence!
        ],
        [
            CellInfo(3, 0, BoundingBox(0, 30, 10, 10), text="Z7-Delta", confidence=0.96),
        ],
    ]
    table = StructuredTable(num_rows=4, num_cols=1, mode="ruled", cells=cells)
    ContextualTableValidator.validate_table(table)

    # Row 2 must be flagged
    assert table.cells[2][0].is_uncertain is True
    assert "Alphanumeric code flagged for review" in table.cells[2][0].validation_warning

    # High confidence codes remain unflagged
    assert table.cells[1][0].is_uncertain is False
    assert table.cells[3][0].is_uncertain is False


def test_original_crop_preserved_for_review():
    """Verify that CellInfo preserves the raw unmodified crop for human review."""
    raw_crop = np.zeros((45, 60, 3), dtype=np.uint8)
    cell = CellInfo(
        row_idx=1,
        col_idx=1,
        bbox=BoundingBox(10, 20, 60, 45),
        text="Sample",
        original_crop=raw_crop,
    )
    assert cell.original_crop is not None
    assert cell.original_crop.shape == (45, 60, 3)
