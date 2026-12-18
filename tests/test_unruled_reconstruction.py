"""Comprehensive test suite for Phase 8C: Unruled Table Reconstruction Engine."""

import pytest
import numpy as np
import cv2
from pathlib import Path
from PIL import Image, ImageDraw

from ink2excel.core.table_detection import BoundingBox, CellInfo, TableLayout, TableDetector
from ink2excel.core.unruled_reconstruction import (
    UnruledTableReconstructor,
    UnruledToken,
    UnruledRow,
    ColumnCluster,
)


def test_unruled_standard_table_case2():
    """Test standard aligned unruled table (Test Case 2 image)."""
    case2_path = Path("benchmark/dataset/case2_unruled_aligned/image.png")
    assert case2_path.exists(), "Benchmark Case 2 image must exist"

    gray = cv2.imread(str(case2_path), cv2.IMREAD_GRAYSCALE)
    _, bin_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    inv_bin = cv2.bitwise_not(bin_img)

    reconstructor = UnruledTableReconstructor()
    layout = reconstructor.reconstruct(inv_bin)

    assert layout.mode == "unruled"
    assert layout.num_rows == 4, f"Expected 4 rows, got {layout.num_rows}"
    assert layout.num_cols == 4, f"Expected 4 columns, got {layout.num_cols}"
    assert len(layout.cells) == 16, f"Expected 16 cells, got {len(layout.cells)}"

    # Check that each row has 4 cells, sequentially ordered col 0..3
    matrix = layout.to_matrix()
    for r_idx in range(4):
        for c_idx in range(4):
            cell = matrix[r_idx][c_idx]
            assert cell is not None, f"Missing cell at row {r_idx}, col {c_idx}"
            assert cell.row_idx == r_idx
            assert cell.col_idx == c_idx
            assert cell.bbox.w > 20
            assert cell.bbox.h > 10


def test_unruled_empty_cell_placement_dp():
    """
    Test dynamic programming alignment when rows have fewer entries than columns.
    Ensures empty cells are kept in their correct positions and subsequent cells
    are not shifted left.
    """
    reconstructor = UnruledTableReconstructor()
    # 4 columns: C0 (~100), C1 (~300), C2 (~500), C3 (~700)
    # Row 0: All 4 columns present
    # Row 1: C0, C2, C3 present (C1 is missing)
    # Row 2: C1, C2 present (C0 and C3 are missing)
    # Row 3: C0, C1 present (C2 and C3 are missing)
    tokens = [
        # Row 0 (full)
        UnruledToken(BoundingBox(100, 40, 60, 24), 60, text="HeaderA"),
        UnruledToken(BoundingBox(300, 40, 60, 24), 60, text="HeaderB"),
        UnruledToken(BoundingBox(500, 40, 60, 24), 60, text="HeaderC"),
        UnruledToken(BoundingBox(700, 40, 60, 24), 60, text="HeaderD"),
        # Row 1 (C1 missing)
        UnruledToken(BoundingBox(98, 110, 62, 24), 130, text="ValA1"),
        UnruledToken(BoundingBox(505, 110, 58, 24), 130, text="ValC1"),
        UnruledToken(BoundingBox(702, 110, 55, 24), 130, text="ValD1"),
        # Row 2 (C0, C3 missing)
        UnruledToken(BoundingBox(302, 180, 56, 24), 200, text="ValB2"),
        UnruledToken(BoundingBox(498, 180, 64, 24), 200, text="ValC2"),
        # Row 3 (C2, C3 missing)
        UnruledToken(BoundingBox(102, 250, 58, 24), 270, text="ValA3"),
        UnruledToken(BoundingBox(298, 250, 62, 24), 270, text="ValB3"),
    ]

    layout = reconstructor.reconstruct_from_tokens(tokens, (350, 900))

    assert layout.num_rows == 4
    assert layout.num_cols == 4
    matrix = layout.to_matrix()

    # Row 0
    assert matrix[0][0].text == "HeaderA" and not matrix[0][0].is_empty
    assert matrix[0][1].text == "HeaderB" and not matrix[0][1].is_empty
    assert matrix[0][2].text == "HeaderC" and not matrix[0][2].is_empty
    assert matrix[0][3].text == "HeaderD" and not matrix[0][3].is_empty

    # Row 1: C1 missing
    assert matrix[1][0].text == "ValA1" and not matrix[1][0].is_empty
    assert matrix[1][1].is_empty, "Col 1 in Row 1 must be empty"
    assert matrix[1][2].text == "ValC1" and not matrix[1][2].is_empty
    assert matrix[1][3].text == "ValD1" and not matrix[1][3].is_empty

    # Row 2: C0 and C3 missing
    assert matrix[2][0].is_empty, "Col 0 in Row 2 must be empty"
    assert matrix[2][1].text == "ValB2" and not matrix[2][1].is_empty
    assert matrix[2][2].text == "ValC2" and not matrix[2][2].is_empty
    assert matrix[2][3].is_empty, "Col 3 in Row 2 must be empty"

    # Row 3: C2 and C3 missing
    assert matrix[3][0].text == "ValA3" and not matrix[3][0].is_empty
    assert matrix[3][1].text == "ValB3" and not matrix[3][1].is_empty
    assert matrix[3][2].is_empty, "Col 2 in Row 3 must be empty"
    assert matrix[3][3].is_empty, "Col 3 in Row 3 must be empty"


def test_unruled_multi_word_token_fusion():
    """
    Test multi-word value fusion within table cells.
    Values like 'San Francisco' and 'Lead Architect' must not split into multiple columns.
    """
    reconstructor = UnruledTableReconstructor()

    tokens = [
        # Header Row
        UnruledToken(BoundingBox(80, 50, 60, 24), 70, text="Employee"),
        UnruledToken(BoundingBox(280, 50, 60, 24), 70, text="Position"),
        UnruledToken(BoundingBox(540, 50, 50, 24), 70, text="Location"),
        # Row 1: 'Lead' + 'Systems' + 'Architect' (all in Col 1)
        # 'San' + 'Francisco' (in Col 2)
        UnruledToken(BoundingBox(80, 120, 50, 24), 140, text="Sarah"),
        UnruledToken(BoundingBox(280, 120, 45, 24), 140, text="Lead"),
        UnruledToken(BoundingBox(332, 120, 75, 24), 140, text="Systems"),
        UnruledToken(BoundingBox(414, 120, 85, 24), 140, text="Architect"),
        UnruledToken(BoundingBox(540, 120, 38, 24), 140, text="San"),
        UnruledToken(BoundingBox(585, 120, 95, 24), 140, text="Francisco"),
        # Row 2: 'John' + 'Doe' (in Col 0), 'Director' (in Col 1), 'New' + 'York' (in Col 2)
        UnruledToken(BoundingBox(80, 190, 48, 24), 210, text="John"),
        UnruledToken(BoundingBox(135, 190, 40, 24), 210, text="Doe"),
        UnruledToken(BoundingBox(280, 190, 78, 24), 210, text="Director"),
        UnruledToken(BoundingBox(540, 190, 42, 24), 210, text="New"),
        UnruledToken(BoundingBox(590, 190, 52, 24), 210, text="York"),
    ]

    layout = reconstructor.reconstruct_from_tokens(tokens, (300, 800))

    assert layout.num_rows == 3
    assert layout.num_cols == 3

    matrix = layout.to_matrix()
    assert matrix[1][0].text == "Sarah"
    assert "Lead Systems Architect" == matrix[1][1].text
    assert "San Francisco" == matrix[1][2].text

    assert "John Doe" == matrix[2][0].text
    assert matrix[2][1].text == "Director"
    assert "New York" == matrix[2][2].text


def test_unruled_mixed_text_and_numeric_columns_alignment():
    """
    Test column alignment detection: left-aligned text vs right-aligned numbers.
    """
    reconstructor = UnruledTableReconstructor()

    # Col 0: Names (left aligned at x=100)
    # Col 1: Quantities (right aligned at x2=380)
    # Col 2: Amounts (right aligned at x2=600)
    tokens = [
        # Row 0 (Headers)
        UnruledToken(BoundingBox(100, 40, 50, 24), 60, text="Item"),
        UnruledToken(BoundingBox(320, 40, 60, 24), 60, text="Quantity"),
        UnruledToken(BoundingBox(530, 40, 70, 24), 60, text="Amount"),
        # Row 1
        UnruledToken(BoundingBox(100, 100, 80, 24), 120, text="Keyboard"),
        UnruledToken(BoundingBox(360, 100, 20, 24), 120, text="15"),      # x2 = 380
        UnruledToken(BoundingBox(510, 100, 90, 24), 120, text="$1,250.00"),# x2 = 600
        # Row 2
        UnruledToken(BoundingBox(100, 160, 50, 24), 180, text="Mouse"),
        UnruledToken(BoundingBox(345, 160, 35, 24), 180, text="120"),     # x2 = 380
        UnruledToken(BoundingBox(535, 160, 65, 24), 180, text="$450.50"), # x2 = 600
        # Row 3
        UnruledToken(BoundingBox(100, 220, 120, 24), 240, text="Ultra Monitor"),
        UnruledToken(BoundingBox(370, 220, 10, 24), 240, text="5"),       # x2 = 380
        UnruledToken(BoundingBox(490, 220, 110, 24), 240, text="$3,800.00"),# x2 = 600
    ]

    layout = reconstructor.reconstruct_from_tokens(tokens, (300, 800))
    assert layout.num_rows == 4
    assert layout.num_cols == 3

    # Check that reconstructor identified column alignments
    rows = reconstructor._group_tokens_into_rows(tokens)
    rows = reconstructor._fuse_multi_word_tokens(rows)
    clusters = reconstructor._discover_columns(rows, 800)

    assert len(clusters) == 3
    # Col 0 has left variance 0 -> left aligned
    assert clusters[0].alignment == "left"
    # Col 1 and 2 have right variance 0 -> right aligned
    assert clusters[1].alignment == "right"
    assert clusters[2].alignment == "right"


def test_unruled_irregular_handwriting_spacing():
    """
    Test handwriting with irregular vertical baselines and uneven word spacing.
    """
    reconstructor = UnruledTableReconstructor()

    # Baseline jiggles slightly (+/- 6px) across the row
    tokens = [
        # Row 0: baseline ~ 60
        UnruledToken(BoundingBox(80, 42, 50, 25), 62, text="Code"),
        UnruledToken(BoundingBox(250, 38, 70, 24), 58, text="Product"),
        UnruledToken(BoundingBox(480, 44, 45, 26), 64, text="Status"),
        # Row 1: baseline ~ 130
        UnruledToken(BoundingBox(82, 112, 45, 23), 128, text="P01"),
        UnruledToken(BoundingBox(248, 116, 60, 25), 134, text="Widget"),
        UnruledToken(BoundingBox(478, 110, 52, 24), 127, text="Active"),
        # Row 2: baseline ~ 205
        UnruledToken(BoundingBox(79, 188, 48, 25), 206, text="P02"),
        UnruledToken(BoundingBox(253, 185, 65, 26), 204, text="Gadget"),
        UnruledToken(BoundingBox(482, 192, 60, 23), 208, text="Pending"),
    ]

    layout = reconstructor.reconstruct_from_tokens(tokens, (300, 700))

    assert layout.num_rows == 3
    assert layout.num_cols == 3
    matrix = layout.to_matrix()
    assert matrix[0][0].text == "Code"
    assert matrix[1][1].text == "Widget"
    assert matrix[2][2].text == "Pending"


def test_unruled_merged_wide_heading_detection():
    """
    Test that wide / merged headings spanning multiple columns are detected
    with colspan > 1 and do not corrupt column center discovery.
    """
    reconstructor = UnruledTableReconstructor()

    tokens = [
        # Row 0: Spanning Section Header across 3 columns
        UnruledToken(BoundingBox(80, 20, 520, 30), 45, text="Q3 Performance Metrics"),
        # Row 1: Column Headers
        UnruledToken(BoundingBox(80, 80, 50, 24), 100, text="Region"),
        UnruledToken(BoundingBox(280, 80, 50, 24), 100, text="Target"),
        UnruledToken(BoundingBox(480, 80, 50, 24), 100, text="Actual"),
        # Row 2: Data
        UnruledToken(BoundingBox(80, 140, 60, 24), 160, text="North"),
        UnruledToken(BoundingBox(280, 140, 55, 24), 160, text="100K"),
        UnruledToken(BoundingBox(480, 140, 55, 24), 160, text="112K"),
    ]

    layout = reconstructor.reconstruct_from_tokens(tokens, (250, 700))

    assert layout.num_rows == 3
    assert layout.num_cols == 3
    matrix = layout.to_matrix()

    # Row 0 has spanning heading
    assert matrix[0][0].text == "Q3 Performance Metrics"
    assert matrix[0][0].colspan == 3
    assert matrix[0][1].is_empty
    assert matrix[0][2].is_empty

    # Row 1 has 3 normal columns
    assert matrix[1][0].text == "Region" and matrix[1][0].colspan == 1
    assert matrix[1][1].text == "Target" and matrix[1][1].colspan == 1
    assert matrix[1][2].text == "Actual" and matrix[1][2].colspan == 1


def test_separation_of_ocr_and_table_reconstruction():
    """
    Test that table reconstruction operates purely on geometry and locations,
    allowing OCR results to be plugged in independently.
    """
    boxes = [
        BoundingBox(50, 50, 60, 20),
        BoundingBox(200, 50, 60, 20),
        BoundingBox(50, 100, 60, 20),
        BoundingBox(200, 100, 60, 20),
    ]
    texts = ["Col1", "Col2", "Val1", "Val2"]
    confidences = [0.99, 0.98, 0.95, 0.92]

    reconstructor = UnruledTableReconstructor()
    layout = reconstructor.reconstruct_from_boxes(
        boxes=boxes,
        img_shape=(200, 400),
        texts=texts,
        confidences=confidences,
    )

    assert layout.num_rows == 2
    assert layout.num_cols == 2
    matrix = layout.to_matrix()
    assert matrix[0][0].text == "Col1"
    assert matrix[0][0].confidence == 0.99
    assert matrix[1][1].text == "Val2"
    assert matrix[1][1].confidence == 0.92
