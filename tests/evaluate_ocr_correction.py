"""Evaluation script for Phase 8F: Context-Aware OCR Correction Engine.

Evaluates the correction engine on:
- Test Case 2: Unruled Aligned Table (case2_unruled_aligned)
- Test Case 3: Financial Records Table (case3_financial_records)
- Test Case 4: Difficult Handwriting & Uneven Spacing (case4_difficult_handwriting)

Measures:
- Accuracy improvement (Char & Exact Match)
- Number of correct auto-accepted corrections
- Number of suggested corrections for review
- Number of incorrect automatic corrections (must be 0)
- Preserves raw OCR output on original_text
- Exports report to benchmark/results/ocr_correction_results.json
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

# Strict offline execution
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch
torch.set_num_threads(4)

from ink2excel.core.preprocessing import preprocess_image
from ink2excel.core.table_detection import TableDetector
from ink2excel.core.table_reconstruction import TableReconstructionEngine
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from ink2excel.core.ocr_correction import ContextAwareCorrectionEngine
from benchmark.evaluator import evaluate_table_result, BenchmarkCaseResult

DATASET_ROOT = PROJECT_ROOT / "benchmark" / "dataset"
RESULTS_ROOT = PROJECT_ROOT / "benchmark" / "results"
RESULTS_ROOT.mkdir(parents=True, exist_ok=True)


def evaluate_cases() -> Dict[str, Any]:
    """Run evaluation on Test Cases 2, 3, and 4."""
    cases_to_test = [
        "case2_unruled_aligned",
        "case3_financial_records",
        "case4_difficult_handwriting",
    ]

    print("=" * 80)
    print("PHASE 8F EVALUATION: CONTEXT-AWARE OCR CORRECTION ENGINE")
    print("=" * 80)

    rec_service = HandwritingRecognitionService()
    engine = TableReconstructionEngine(recognition_service=rec_service)

    # Load baseline summary for comparison
    baseline_file = RESULTS_ROOT / "baseline_results.json"
    baseline_dict = {}
    if baseline_file.exists():
        with open(baseline_file, "r", encoding="utf-8") as f:
            b_data = json.load(f)
            for c in b_data.get("cases", []):
                baseline_dict[c["case_id"]] = c

    case_reports = []
    total_auto_corrections = 0
    total_incorrect_auto_corrections = 0

    for case_id in cases_to_test:
        case_dir = DATASET_ROOT / case_id
        img_path = case_dir / "image.png"
        gt_path = case_dir / "ground_truth.json"

        with open(gt_path, "r", encoding="utf-8") as f:
            gt = json.load(f)

        print(f"\nEvaluating: {gt.get('name', case_id)}...")
        t0 = time.time()
        prep_result = preprocess_image(img_path)
        table = engine.reconstruct_table(prep_result)
        elapsed = time.time() - t0

        res: BenchmarkCaseResult = evaluate_table_result(table, gt, elapsed)

        # Baseline stats
        b_case = baseline_dict.get(case_id, {})
        b_char_acc = b_case.get("mean_char_accuracy", 0.0)
        b_exact = b_case.get("exact_cell_matches", 0)
        total_cells = b_case.get("total_expected_cells", res.total_expected_cells)

        # Check for incorrect automatic corrections
        case_auto_corrections = 0
        case_incorrect_auto = 0
        cell_logs = []

        for r in range(table.num_rows):
            for c in range(table.num_cols):
                cell = table.cells[r][c]
                exp = gt["grid"][r][c] if r < len(gt["grid"]) and c < len(gt["grid"][r]) else ""

                if cell.corrected_text and cell.corrected_text != cell.original_text:
                    case_auto_corrections += 1
                    is_correct = (cell.corrected_text.lower() == exp.lower())
                    if not is_correct:
                        case_incorrect_auto += 1

                    cell_logs.append({
                        "row": r,
                        "col": c,
                        "original_ocr": cell.original_text,
                        "corrected": cell.corrected_text,
                        "expected": exp,
                        "is_correct": is_correct,
                        "reason": cell.correction_reason,
                    })

        total_auto_corrections += case_auto_corrections
        total_incorrect_auto_corrections += case_incorrect_auto

        print(f"  Character Accuracy : {b_char_acc*100:.1f}% -> {res.mean_char_accuracy*100:.1f}%")
        print(f"  Exact Cell Matches : {b_exact}/{total_cells} -> {res.exact_cell_matches}/{total_cells}")
        print(f"  Auto Corrections   : {case_auto_corrections} (Incorrect: {case_incorrect_auto})")
        print(f"  Uncertain Flagged  : {res.uncertain_cells_count}")

        case_reports.append({
            "case_id": case_id,
            "name": gt.get("name", case_id),
            "baseline_char_acc": b_char_acc,
            "new_char_acc": res.mean_char_accuracy,
            "baseline_exact_matches": b_exact,
            "new_exact_matches": res.exact_cell_matches,
            "total_cells": total_cells,
            "auto_corrections_count": case_auto_corrections,
            "incorrect_auto_corrections": case_incorrect_auto,
            "uncertain_cells_count": res.uncertain_cells_count,
            "corrections": cell_logs,
        })

    full_report = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_auto_corrections": total_auto_corrections,
        "total_incorrect_auto_corrections": total_incorrect_auto_corrections,
        "cases": case_reports,
    }

    out_file = RESULTS_ROOT / "ocr_correction_results.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2)

    print("\n" + "=" * 80)
    print(f"SUMMARY: Total Auto-Corrections={total_auto_corrections}, Incorrect={total_incorrect_auto_corrections}")
    print(f"Report exported to: {out_file}")
    print("=" * 80)

    return full_report


if __name__ == "__main__":
    evaluate_cases()
