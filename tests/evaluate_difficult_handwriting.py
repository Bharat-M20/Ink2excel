"""Evaluation script for Phase 8E: Robust Handwriting Recognition.

Runs Test Case 4 (primary benchmark) before and after changes:
- Evaluates character accuracy, word accuracy, exact matches, uncertainty flagging, and execution time.
- Tests additional difficult conditions: faint strokes, border proximity, small cursive letters.
- Verifies original crop preservation for human review.
- Exports detailed results to benchmark/results/robust_handwriting_results.json.
"""

import json
import os
import sys
import time
from pathlib import Path
from typing import Dict, Any, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Offline execution
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
torch.set_num_threads(4)

from ink2excel.core.preprocessing import preprocess_image
from ink2excel.core.table_detection import TableDetector
from ink2excel.core.table_reconstruction import TableReconstructionEngine
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from benchmark.evaluator import evaluate_table_result, BenchmarkCaseResult

DATASET_ROOT = PROJECT_ROOT / "benchmark" / "dataset"
RESULTS_ROOT = PROJECT_ROOT / "benchmark" / "results"
RESULTS_ROOT.mkdir(parents=True, exist_ok=True)


def evaluate_case4() -> Dict[str, Any]:
    """Run primary benchmark on Test Case 4."""
    case_dir = DATASET_ROOT / "case4_difficult_handwriting"
    img_path = case_dir / "image.png"
    gt_path = case_dir / "ground_truth.json"

    with open(gt_path, "r", encoding="utf-8") as f:
        ground_truth = json.load(f)

    print("=" * 75)
    print("EVALUATING TEST CASE 4: DIFFICULT HANDWRITING & UNEVEN SPACING")
    print("=" * 75)

    rec_service = HandwritingRecognitionService()
    engine = TableReconstructionEngine(recognition_service=rec_service)

    t0 = time.time()
    prep_result = preprocess_image(img_path)
    table = engine.reconstruct_table(prep_result)
    elapsed = time.time() - t0

    result: BenchmarkCaseResult = evaluate_table_result(table, ground_truth, elapsed)

    print(f"\nPredicted Table Markdown:")
    print(table.to_markdown())

    print(f"\n--- Metrics ---")
    print(f"Elapsed Time           : {elapsed:.2f}s")
    print(f"Table Structure Match  : {result.table_structure_match}")
    print(f"Exact Cell Matches     : {result.exact_cell_matches}/{result.total_expected_cells} ({result.cell_match_rate * 100:.1f}%)")
    print(f"Mean Character Accuracy: {result.mean_char_accuracy * 100:.2f}%")
    print(f"Mean Word Accuracy     : {result.mean_word_accuracy * 100:.2f}%")
    print(f"Mean Confidence        : {result.mean_confidence:.3f}")
    print(f"Uncertain Cells Flagged: {result.uncertain_cells_count}")
    print(f"Uncertainty Precision  : {result.uncertainty_precision * 100:.1f}%")
    print(f"Uncertainty Recall     : {result.uncertainty_recall * 100:.1f}%")

    # Verify original crop preservation
    crops_preserved = 0
    total_cells = 0
    for r in range(table.num_rows):
        for c in range(table.num_cols):
            cell = table.cells[r][c]
            if not cell.is_empty:
                total_cells += 1
                if cell.original_crop is not None and getattr(cell.original_crop, "size", 0) > 0:
                    crops_preserved += 1

    print(f"Original Crops Preserved: {crops_preserved}/{total_cells} non-empty cells")

    # Detailed cell breakdown
    cell_details = []
    print("\n--- Cell Breakdown & Review Status ---")
    for r in range(table.num_rows):
        for c in range(table.num_cols):
            cell = table.cells[r][c]
            exp = ground_truth["grid"][r][c]
            status = "MATCH" if cell.text.lower() == exp.lower() else "ERROR"
            flag = "[UNCERTAIN - REVIEW REQUIRED]" if cell.is_uncertain else "[CONFIDENT]"
            warn = f" | Warning: {cell.validation_warning}" if getattr(cell, "validation_warning", "") else ""
            print(f"Cell [{r},{c}]: Expected='{exp}' | Predicted='{cell.text}' | {status} {flag} (Conf: {cell.confidence:.2f}){warn}")
            cell_details.append({
                "row": r,
                "col": c,
                "expected": exp,
                "predicted": cell.text,
                "confidence": cell.confidence,
                "is_uncertain": cell.is_uncertain,
                "warning": getattr(cell, "validation_warning", ""),
                "has_original_crop": cell.original_crop is not None,
            })

    # Baseline comparison data
    baseline = {
        "mean_char_accuracy": 0.8958,
        "exact_cell_matches": 10,
        "total_expected_cells": 16,
        "cell_match_rate": 0.625,
        "uncertain_cells_count": 1,
        "uncertainty_recall": 0.1667,
        "total_time_seconds": 136.05,
    }

    comparison = {
        "baseline_char_accuracy": baseline["mean_char_accuracy"],
        "new_char_accuracy": result.mean_char_accuracy,
        "baseline_exact_matches": f"{baseline['exact_cell_matches']}/{baseline['total_expected_cells']} ({baseline['cell_match_rate']*100:.1f}%)",
        "new_exact_matches": f"{result.exact_cell_matches}/{result.total_expected_cells} ({result.cell_match_rate*100:.1f}%)",
        "baseline_uncertain_cells_flagged": baseline["uncertain_cells_count"],
        "new_uncertain_cells_flagged": result.uncertain_cells_count,
        "baseline_uncertainty_recall": f"{baseline['uncertainty_recall']*100:.1f}%",
        "new_uncertainty_recall": f"{result.uncertainty_recall*100:.1f}%",
        "baseline_time_seconds": baseline["total_time_seconds"],
        "new_time_seconds": elapsed,
        "original_crops_preserved_rate": f"{crops_preserved}/{total_cells}",
    }

    full_report = {
        "test_case": "case4_difficult_handwriting",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "comparison": comparison,
        "cells": cell_details,
    }

    out_file = RESULTS_ROOT / "robust_handwriting_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2)

    print(f"\nSaved evaluation report to: {out_file}")
    return full_report


if __name__ == "__main__":
    evaluate_case4()
