"""Unit and integration tests for TableReconstructionEngine."""

import pytest
import numpy as np
from pathlib import Path
from unittest.mock import MagicMock

from ink2excel.core.table_detection import BoundingBox, CellInfo, TableLayout, TableDetector
from ink2excel.core.preprocessing import PreprocessingResult
from ink2excel.core.handwriting_recognition import RecognitionResult
from ink2excel.core.table_reconstruction import TableReconstructionEngine, StructuredTable


@pytest.fixture
def mock_recognition_service():
    service = MagicMock()
    # Return canned recognition result
    service.recognize_crop.return_value = RecognitionResult(
        text="Sample Text",
        confidence=0.92,
        is_empty=False,
        is_uncertain=False,
        raw_text="Sample Text",
    )
    return service


@pytest.fixture
def mock_prep_result():
    img = np.full((300, 300), 255, dtype=np.uint8)
    return PreprocessingResult(
        original=np.full((300, 300, 3), 255, dtype=np.uint8),
        resized=np.full((300, 300, 3), 255, dtype=np.uint8),
        grayscale=img,
        denoised=img,
        enhanced=img,
        binarized=img,
        deskewed=img,
        deskew_angle=0.0,
        scale_factor=1.0,
    )


def test_structured_table_markdown():
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 50, 20), text="Name"),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(50, 0, 50, 20), text="Score"),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(0, 20, 50, 20), text="Alice"),
            CellInfo(row_idx=1, col_idx=1, bbox=BoundingBox(50, 20, 50, 20), text="95", is_uncertain=True),
        ],
    ]
    table = StructuredTable(num_rows=2, num_cols=2, mode="ruled", cells=cells)

    md = table.to_markdown()
    assert "Name" in md
    assert "Score" in md
    assert "Alice" in md
    assert "95 (?)" in md  # Uncertain cell marked with (?)


def test_structured_table_to_dict():
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 50, 20), text="Item", confidence=0.95),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(50, 0, 50, 20), text="Qty", confidence=0.88),
        ],
    ]
    table = StructuredTable(num_rows=1, num_cols=2, mode="ruled", cells=cells)
    d = table.to_dict()

    assert d["num_rows"] == 1
    assert d["num_cols"] == 2
    assert d["data"] == [["Item", "Qty"]]
    assert len(d["cells"]) == 1
    assert d["cells"][0][0]["text"] == "Item"


def test_reconstruction_engine_workflow(mock_recognition_service, mock_prep_result):
    detector = MagicMock()
    detector.detect_layout.return_value = TableLayout(
        mode="ruled",
        num_rows=2,
        num_cols=2,
        cells=[
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(10, 10, 40, 30)),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(60, 10, 40, 30)),
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(10, 50, 40, 30)),
            CellInfo(row_idx=1, col_idx=1, bbox=BoundingBox(60, 50, 40, 30)),
        ],
    )

    engine = TableReconstructionEngine(
        table_detector=detector,
        recognition_service=mock_recognition_service,
    )

    result_table = engine.reconstruct_table(mock_prep_result)

    assert result_table.num_rows == 2
    assert result_table.num_cols == 2
    assert result_table.mode == "ruled"
    assert result_table.data[0][0] == "Sample Text"
    assert mock_recognition_service.recognize_crop.call_count == 4
