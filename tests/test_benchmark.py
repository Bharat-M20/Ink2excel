"""Unit tests for Benchmark Evaluator and Dataset structures."""

import pytest
from pathlib import Path
from benchmark.evaluator import (
    levenshtein_distance,
    compute_char_accuracy,
    compute_word_accuracy,
    evaluate_table_result,
    CellEvaluation,
    BenchmarkCaseResult,
)
from ink2excel.core.table_detection import CellInfo, BoundingBox
from ink2excel.core.table_reconstruction import StructuredTable


def test_levenshtein_distance():
    assert levenshtein_distance("", "") == 0
    assert levenshtein_distance("apple", "apple") == 0
    assert levenshtein_distance("kitten", "sitting") == 3
    assert levenshtein_distance("Pencil", "Penc1l") == 1
    assert levenshtein_distance("", "test") == 4
    assert levenshtein_distance("test", "") == 4


def test_compute_char_accuracy():
    # Exact match
    assert compute_char_accuracy("Notebook", "Notebook") == 1.0
    assert compute_char_accuracy("notebook", "Notebook") == 1.0  # case-insensitive check
    assert compute_char_accuracy("", "") == 1.0

    # 1 character error out of 8 -> accuracy = 1 - 1/8 = 0.875
    acc = compute_char_accuracy("Notebo0k", "Notebook")
    assert abs(acc - 0.875) < 1e-4

    # Completely different
    assert compute_char_accuracy("XYZ", "ABC") == 0.0


def test_compute_word_accuracy():
    assert compute_word_accuracy("Alice Lead", "Alice Lead") == 1.0
    assert compute_word_accuracy("Alice Manager", "Alice Lead") == 0.5
    assert compute_word_accuracy("", "") == 1.0
    assert compute_word_accuracy("Total Cost", "") == 0.0


def test_evaluate_table_result():
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 10, 10), text="Item", confidence=0.98),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(10, 0, 10, 10), text="Qty", confidence=0.95),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(0, 10, 10, 10), text="Pencil", confidence=0.92),
            CellInfo(row_idx=1, col_idx=1, bbox=BoundingBox(10, 10, 10, 10), text="20", confidence=0.90),
        ],
    ]
    predicted = StructuredTable(num_rows=2, num_cols=2, mode="ruled", cells=cells)

    gt = {
        "id": "test_case",
        "name": "Test Table",
        "expected_mode": "ruled",
        "grid": [
            ["Item", "Qty"],
            ["Pencil", "20"],
        ],
    }

    res = evaluate_table_result(predicted, gt, processing_time=1.25)
    assert isinstance(res, BenchmarkCaseResult)
    assert res.table_structure_match is True
    assert res.mean_char_accuracy == 1.0
    assert res.mean_word_accuracy == 1.0
    assert res.exact_cell_matches == 4
    assert res.cell_match_rate == 1.0
    assert res.header_detection_accuracy == 1.0
    assert len(res.failed_cells) == 0


def test_benchmark_dataset_integrity():
    from benchmark.runner import DATASET_ROOT
    case_dirs = [d for d in DATASET_ROOT.iterdir() if d.is_dir() and d.name.startswith("case")]
    assert len(case_dirs) >= 4

    for c_dir in case_dirs:
        assert (c_dir / "image.png").exists()
        assert (c_dir / "ground_truth.json").exists()
        assert (c_dir / "expected.xlsx").exists()
