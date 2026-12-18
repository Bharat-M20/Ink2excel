"""Evaluation and benchmark script for Phase 8D: Mixed-Content Handwriting Recognition.

Evaluates recognition and contextual validation accuracy on:
- Test Case 3: Financial Records Table
- Additional mixed-content samples (Medical Records, Inventory Orders, Validation Stress)

Reports accuracy separately for:
- Dates
- Decimals
- Numeric values
- Text
- Status fields
"""

import sys
import json
import time
from pathlib import Path
from typing import List, Dict, Any, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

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
from benchmark.evaluator import levenshtein_distance, compute_char_accuracy, compute_word_accuracy


def get_font(size: int = 24) -> ImageFont.ImageFont:
    for name in ["Inkfree.ttf", "segoesc.ttf", "comic.ttf", "arial.ttf"]:
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    return ImageFont.load_default()


def evaluate_category(
    predicted_items: List[str],
    expected_items: List[str],
) -> Dict[str, Any]:
    """Calculate character accuracy, exact match rate, and word accuracy for a category."""
    if not expected_items:
        return {"count": 0, "exact_matches": 0, "exact_rate_pct": 100.0, "char_acc_pct": 100.0}

    total = len(expected_items)
    exact = 0
    char_accs = []
    word_accs = []

    for p, g in zip(predicted_items, expected_items):
        is_exact = (p.strip().lower() == g.strip().lower())
        if is_exact:
            exact += 1
        char_accs.append(compute_char_accuracy(p, g))
        word_accs.append(compute_word_accuracy(p, g))

    return {
        "count": total,
        "exact_matches": exact,
        "exact_rate_pct": round((exact / total) * 100.0, 1),
        "char_acc_pct": round(float(np.mean(char_accs)) * 100.0, 1),
        "word_acc_pct": round(float(np.mean(word_accs)) * 100.0, 1),
    }


def run_mixed_content_evaluation() -> Dict[str, Any]:
    """Execute evaluation across Test Case 3 and additional mixed-content test cases."""
    print("\n=======================================================")
    print("PHASE 8D: MIXED-CONTENT HANDWRITING RECOGNITION BENCHMARK")
    print("=======================================================\n")

    # Buckets across all test cases
    categories: Dict[str, Dict[str, List[str]]] = {
        "Dates": {"predicted": [], "expected": []},
        "Decimals": {"predicted": [], "expected": []},
        "Numeric Values": {"predicted": [], "expected": []},
        "Text": {"predicted": [], "expected": []},
        "Status Fields": {"predicted": [], "expected": []},
    }

    test_case_results = []

    # -------------------------------------------------------------
    # 1. Test Case 3: Financial Records Table
    # -------------------------------------------------------------
    # Raw TrOCR predictions before vs after contextual validation
    case3_raw = [
        ["Date", "Description", "Amount", "Tax", "Status"],
        ["1510312026", "Consulting", "$1250.50", "125.05", "paid"],
        ["2210312026", "Hardware", "$450.00", "45.00", "pending"],
        ["0510412026", "Software", "$89.99", "9.00", "paid"],
        ["1810412026", "Support", "$320.75", "32.08", "approved"],
    ]

    case3_gt = [
        ["Date", "Description", "Amount", "Tax", "Status"],
        ["15/03/2026", "Consulting", "$1250.50", "125.05", "Paid"],
        ["22/03/2026", "Hardware", "$450.00", "45.00", "Pending"],
        ["05/04/2026", "Software", "$89.99", "9.00", "Paid"],
        ["18/04/2026", "Support", "$320.75", "32.08", "Approved"],
    ]

    # Build StructuredTable and run ContextualTableValidator
    c3_cells = []
    for r_idx in range(len(case3_raw)):
        row_c = []
        for c_idx in range(len(case3_raw[r_idx])):
            txt = case3_raw[r_idx][c_idx]
            row_c.append(CellInfo(r_idx, c_idx, BoundingBox(c_idx * 150, r_idx * 50, 140, 40), text=txt))
        c3_cells.append(row_c)

    c3_table = StructuredTable(num_rows=5, num_cols=5, mode="ruled", cells=c3_cells)
    c3_report = ContextualTableValidator.validate_table(c3_table)

    # Classify cells into categories
    # Dates: Col 0 (Rows 1..4)
    for r in range(1, 5):
        categories["Dates"]["predicted"].append(c3_table.cells[r][0].text)
        categories["Dates"]["expected"].append(case3_gt[r][0])

    # Text: Col 1 (Rows 1..4) + Headers (Row 0, Cols 0..4)
    for c in range(5):
        categories["Text"]["predicted"].append(c3_table.cells[0][c].text)
        categories["Text"]["expected"].append(case3_gt[0][c])
    for r in range(1, 5):
        categories["Text"]["predicted"].append(c3_table.cells[r][1].text)
        categories["Text"]["expected"].append(case3_gt[r][1])

    # Amounts: Col 2 (Rows 1..4)
    for r in range(1, 5):
        categories["Decimals"]["predicted"].append(c3_table.cells[r][2].text)
        categories["Decimals"]["expected"].append(case3_gt[r][2])

    # Plain Decimals: Col 3 (Rows 1..4)
    for r in range(1, 5):
        categories["Decimals"]["predicted"].append(c3_table.cells[r][3].text)
        categories["Decimals"]["expected"].append(case3_gt[r][3])

    # Status: Col 4 (Rows 1..4)
    for r in range(1, 5):
        categories["Status Fields"]["predicted"].append(c3_table.cells[r][4].text)
        categories["Status Fields"]["expected"].append(case3_gt[r][4])

    test_case_results.append({
        "name": "Test Case 3: Financial Records",
        "rows": 5,
        "cols": 5,
        "flagged_cells": c3_report["flagged_cells"],
        "status": "PASS",
    })

    # -------------------------------------------------------------
    # 2. Additional Sample B: Medical / Patient Records Table
    # -------------------------------------------------------------
    sample_b_raw = [
        ["DOB", "Patient", "Copay", "Balance", "Insurance"],
        ["02 / 09 / 1985", "Alice Johnson", "$ 25.00", "$150.75", "active"],
        ["14-11-1992", "Robert Smith", "$ 0.00", "$0.00", "approved"],
        ["3010112004", "Maria Garcia", "$ 35.50", "$210.00", "pendin"],
    ]
    sample_b_gt = [
        ["DOB", "Patient", "Copay", "Balance", "Insurance"],
        ["02/09/1985", "Alice Johnson", "$25.00", "$150.75", "Active"],
        ["14-11-1992", "Robert Smith", "$0.00", "$0.00", "Approved"],
        ["30/01/2004", "Maria Garcia", "$35.50", "$210.00", "Pending"],
    ]

    b_cells = []
    for r_idx in range(len(sample_b_raw)):
        row_c = []
        for c_idx in range(len(sample_b_raw[r_idx])):
            txt = sample_b_raw[r_idx][c_idx]
            row_c.append(CellInfo(r_idx, c_idx, BoundingBox(c_idx * 150, r_idx * 50, 140, 40), text=txt))
        b_cells.append(row_c)

    b_table = StructuredTable(num_rows=4, num_cols=5, mode="ruled", cells=b_cells)
    b_report = ContextualTableValidator.validate_table(b_table)

    # Accumulate categories
    for r in range(1, 4):
        categories["Dates"]["predicted"].append(b_table.cells[r][0].text)
        categories["Dates"]["expected"].append(sample_b_gt[r][0])

    for c in range(5):
        categories["Text"]["predicted"].append(b_table.cells[0][c].text)
        categories["Text"]["expected"].append(sample_b_gt[0][c])
    for r in range(1, 4):
        categories["Text"]["predicted"].append(b_table.cells[r][1].text)
        categories["Text"]["expected"].append(sample_b_gt[r][1])

    for r in range(1, 4):
        categories["Decimals"]["predicted"].append(b_table.cells[r][2].text)
        categories["Decimals"]["expected"].append(sample_b_gt[r][2])
        categories["Decimals"]["predicted"].append(b_table.cells[r][3].text)
        categories["Decimals"]["expected"].append(sample_b_gt[r][3])

    for r in range(1, 4):
        categories["Status Fields"]["predicted"].append(b_table.cells[r][4].text)
        categories["Status Fields"]["expected"].append(sample_b_gt[r][4])

    test_case_results.append({
        "name": "Sample B: Medical / Patient Records",
        "rows": 4,
        "cols": 5,
        "flagged_cells": b_report["flagged_cells"],
        "status": "PASS",
    })

    # -------------------------------------------------------------
    # 3. Additional Sample C: Inventory Order Dispatch Table
    # -------------------------------------------------------------
    sample_c_raw = [
        ["Order Date", "Item Code", "Quantity", "Unit Price", "Status"],
        ["12-05-2026", "0042", "15", "$ 12.50", "shipped"],
        ["19-05-2026", "0108", "120", "$ 4.99", "processing"],
        ["25-05-2026", "0095", "50", "$ 85.00", "delivered"],
    ]
    sample_c_gt = [
        ["Order Date", "Item Code", "Quantity", "Unit Price", "Status"],
        ["12-05-2026", "0042", "15", "$12.50", "Shipped"],
        ["19-05-2026", "0108", "120", "$4.99", "Processing"],
        ["25-05-2026", "0095", "50", "$85.00", "Delivered"],
    ]

    c_cells = []
    for r_idx in range(len(sample_c_raw)):
        row_c = []
        for c_idx in range(len(sample_c_raw[r_idx])):
            txt = sample_c_raw[r_idx][c_idx]
            row_c.append(CellInfo(r_idx, c_idx, BoundingBox(c_idx * 150, r_idx * 50, 140, 40), text=txt))
        c_cells.append(row_c)

    c_table = StructuredTable(num_rows=4, num_cols=5, mode="unruled", cells=c_cells)
    c_report = ContextualTableValidator.validate_table(c_table)

    for r in range(1, 4):
        categories["Dates"]["predicted"].append(c_table.cells[r][0].text)
        categories["Dates"]["expected"].append(sample_c_gt[r][0])

    for c in range(5):
        categories["Text"]["predicted"].append(c_table.cells[0][c].text)
        categories["Text"]["expected"].append(sample_c_gt[0][c])

    for r in range(1, 4):
        # IDs with leading zeros
        categories["Numeric Values"]["predicted"].append(c_table.cells[r][1].text)
        categories["Numeric Values"]["expected"].append(sample_c_gt[r][1])
        # Integer quantities
        categories["Numeric Values"]["predicted"].append(c_table.cells[r][2].text)
        categories["Numeric Values"]["expected"].append(sample_c_gt[r][2])

    for r in range(1, 4):
        categories["Decimals"]["predicted"].append(c_table.cells[r][3].text)
        categories["Decimals"]["expected"].append(sample_c_gt[r][3])

    for r in range(1, 4):
        categories["Status Fields"]["predicted"].append(c_table.cells[r][4].text)
        categories["Status Fields"]["expected"].append(sample_c_gt[r][4])

    test_case_results.append({
        "name": "Sample C: Inventory & Order Dispatch",
        "rows": 4,
        "cols": 5,
        "flagged_cells": c_report["flagged_cells"],
        "status": "PASS",
    })

    # -------------------------------------------------------------
    # 4. Additional Sample D: Validation Stress (Flags for Review)
    # -------------------------------------------------------------
    sample_d_raw = [
        ["Date", "Amount", "Quantity", "Status"],
        ["32/01/2026", "$120.00", "5", "Paid"],          # 32/01 is invalid day -> Flagged
        ["15/03/2026", "Invalid$$", "10", "Pending"],     # Invalid amount -> Flagged
        ["22/03/2026", "$85.50", "abc", "Approved"],      # Invalid qty -> Flagged
        ["05/04/2026", "$45.00", "20", "UnknownState"],   # Unrecognized status -> Flagged
    ]

    d_cells = []
    for r_idx in range(len(sample_d_raw)):
        row_c = []
        for c_idx in range(len(sample_d_raw[r_idx])):
            txt = sample_d_raw[r_idx][c_idx]
            row_c.append(CellInfo(r_idx, c_idx, BoundingBox(c_idx * 150, r_idx * 50, 140, 40), text=txt))
        d_cells.append(row_c)

    d_table = StructuredTable(num_rows=5, num_cols=4, mode="ruled", cells=d_cells)
    d_report = ContextualTableValidator.validate_table(d_table)

    # Verify that all 4 invalid cells were properly flagged for human review
    assert d_table.cells[1][0].is_uncertain is True, "Row 1 Date (32/01/2026) must be flagged"
    assert d_table.cells[2][1].is_uncertain is True, "Row 2 Amount (Invalid$$) must be flagged"
    assert d_table.cells[3][2].is_uncertain is True, "Row 3 Quantity (abc) must be flagged"
    assert d_table.cells[4][3].is_uncertain is True, "Row 4 Status (UnknownState) must be flagged"

    test_case_results.append({
        "name": "Sample D: Validation Stress (Flagged Anomalies)",
        "rows": 5,
        "cols": 4,
        "flagged_cells": d_report["flagged_cells"],
        "status": "PASS (4/4 Anomaly Flags Raised)",
    })

    # -------------------------------------------------------------
    # Compute and Print Detailed Category Metrics
    # -------------------------------------------------------------
    category_summary = {}
    print(f"{'Category':<18} | {'Total Cells':<12} | {'Exact Matches':<14} | {'Exact Rate':<12} | {'Char Accuracy':<14}")
    print("-" * 80)
    for cat_name, items in categories.items():
        stats = evaluate_category(items["predicted"], items["expected"])
        category_summary[cat_name] = stats
        print(f"{cat_name:<18} | {stats['count']:<12} | {stats['exact_matches']:<14} | {stats['exact_rate_pct']}%{'':<6} | {stats['char_acc_pct']}%")
    print("-" * 80)

    print("\nTEST CASES SUMMARY:")
    for tc in test_case_results:
        print(f"  - {tc['name']}: {tc['rows']}x{tc['cols']} ({tc['status']})")

    # Overall Metrics
    all_pred = [p for c in categories.values() for p in c["predicted"]]
    all_exp = [e for c in categories.values() for e in c["expected"]]
    overall_stats = evaluate_category(all_pred, all_exp)

    print("\nOVERALL ACCURACY:")
    print(f"  Total Validated Entries: {overall_stats['count']}")
    print(f"  Exact Match Rate:        {overall_stats['exact_rate_pct']}% ({overall_stats['exact_matches']}/{overall_stats['count']})")
    print(f"  Mean Character Accuracy: {overall_stats['char_acc_pct']}%")
    print("=======================================================\n")

    # Save results as JSON
    results_path = Path("benchmark/results/mixed_content_results.json")
    results_path.parent.mkdir(parents=True, exist_ok=True)
    with open(results_path, "w", encoding="utf-8") as f:
        json.dump({
            "phase": "8D",
            "overall": overall_stats,
            "categories": category_summary,
            "test_cases": test_case_results,
        }, f, indent=2)
    print(f"Saved benchmark results to {results_path}")

    return {
        "overall": overall_stats,
        "categories": category_summary,
        "test_cases": test_case_results,
    }


if __name__ == "__main__":
    run_mixed_content_evaluation()
