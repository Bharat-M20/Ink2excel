"""Unit tests for table and cell layout detection."""

import pytest
import numpy as np
import cv2
from pathlib import Path
from PIL import Image, ImageDraw

from ink2excel.core.table_detection import (
    BoundingBox,
    CellInfo,
    TableLayout,
    TableDetector,
)


@pytest.fixture
def ruled_table_image(tmp_path: Path) -> np.ndarray:
    """Create a binary image with a clean 3x3 ruled grid table."""
    w, h = 600, 400
    img = np.full((h, w), 255, dtype=np.uint8)

    # Outer table border: (50, 50) to (550, 350)
    cv2.rectangle(img, (50, 50), (550, 350), 0, 3)

    # Horizontal lines: y = 150, 250
    cv2.line(img, (50, 150), (550, 150), 0, 2)
    cv2.line(img, (50, 250), (550, 250), 0, 2)

    # Vertical lines: x = 200, 380
    cv2.line(img, (200, 50), (200, 350), 0, 2)
    cv2.line(img, (380, 50), (380, 350), 0, 2)

    return img


@pytest.fixture
def unruled_table_image(tmp_path: Path) -> np.ndarray:
    """Create a binary image with text arranged in rows and columns without borders."""
    w, h = 600, 400
    img = np.full((h, w), 255, dtype=np.uint8)

    # 3 rows, 3 columns of text blocks
    rows_y = [80, 180, 280]
    cols_x = [80, 260, 440]

    for y in rows_y:
        for x in cols_x:
            # Draw synthetic text block
            cv2.rectangle(img, (x, y), (x + 80, y + 25), 0, -1)

    return img


def test_bounding_box_geometry():
    box1 = BoundingBox(x=10, y=20, w=50, h=40)
    assert box1.x2 == 60
    assert box1.y2 == 60
    assert box1.center_x == 35.0
    assert box1.center_y == 40.0
    assert box1.area == 2000

    # Test vertical overlap
    box2 = BoundingBox(x=80, y=25, w=60, h=35)  # Same row
    assert box1.overlaps_vertically(box2, min_overlap_ratio=0.4) is True

    box3 = BoundingBox(x=10, y=100, w=50, h=40) # Different row
    assert box1.overlaps_vertically(box3, min_overlap_ratio=0.4) is False


def test_bounding_box_crop():
    canvas = np.arange(10000, dtype=np.uint8).reshape((100, 100))
    box = BoundingBox(x=10, y=10, w=20, h=30)
    crop = box.crop_from(canvas)
    assert crop.shape == (30, 20)


def test_detect_ruled_table(ruled_table_image: np.ndarray):
    detector = TableDetector()
    layout = detector.detect_layout(ruled_table_image)

    assert layout.mode == "ruled"
    assert layout.num_rows == 3
    assert layout.num_cols == 3
    assert len(layout.cells) == 9
    assert layout.boundary is not None
    assert layout.boundary.w > 400
    assert layout.boundary.h > 200


def test_detect_unruled_table(unruled_table_image: np.ndarray):
    detector = TableDetector()
    layout = detector.detect_layout(unruled_table_image)

    assert layout.mode == "unruled"
    assert layout.num_rows == 3
    assert layout.num_cols == 3
    assert len(layout.cells) >= 9


def test_table_layout_matrix_conversion(ruled_table_image: np.ndarray):
    detector = TableDetector()
    layout = detector.detect_layout(ruled_table_image)
    matrix = layout.to_matrix()

    assert len(matrix) == 3
    assert len(matrix[0]) == 3
    assert matrix[0][0] is not None
    assert matrix[0][0].row_idx == 0
    assert matrix[0][0].col_idx == 0
