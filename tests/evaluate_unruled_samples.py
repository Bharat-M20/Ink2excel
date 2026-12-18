"""Evaluation and benchmark script for Phase 8C: Unruled Table Reconstruction.

Generates realistic unruled test samples and evaluates:
- Correctly reconstructed rows
- Correctly detected columns
- Cells assigned to wrong columns
- Missing cells
- Extra cells
- Processing time
"""

import time
import json
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from typing import List, Dict, Any, Tuple
import numpy as np
import cv2
from PIL import Image, ImageDraw, ImageFont

from ink2excel.core.unruled_reconstruction import UnruledTableReconstructor
from ink2excel.core.table_detection import BoundingBox, TableLayout


def get_font(size: int = 24) -> ImageFont.ImageFont:
    for name in ["Inkfree.ttf", "segoesc.ttf", "comic.ttf", "arial.ttf"]:
        p = Path("C:/Windows/Fonts") / name
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass
    return ImageFont.load_default()


def create_sample_multi_word(out_dir: Path) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Sample 2: Multi-word values that must not split across columns."""
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = 950, 480
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = get_font(23)

    grid = [
        ["Full Name", "Job Role", "Office City", "Annual Salary"],
        ["Sarah Jenkins", "Lead Systems Architect", "San Francisco", "$185,000"],
        ["David Miller", "Senior Product Manager", "New York", "$165,000"],
        ["Emily Watson", "Senior Data Scientist", "Los Angeles", "$172,000"],
    ]

    col_x = [60, 260, 560, 780]
    row_y = [70, 160, 250, 340]

    for r_idx in range(4):
        for c_idx in range(4):
            text = grid[r_idx][c_idx]
            draw.text((col_x[c_idx], row_y[r_idx]), text, font=font, fill=(25, 25, 35))

    img_path = out_dir / "sample_multi_word.png"
    img.save(img_path)

    gray = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
    _, bin_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    inv_bin = cv2.bitwise_not(bin_img)

    meta = {
        "name": "Sample 2: Multi-Word Values Table",
        "expected_rows": 4,
        "expected_cols": 4,
        "col_x": col_x,
        "row_y": row_y,
        "grid": grid,
    }
    return inv_bin, meta


def create_sample_empty_cells(out_dir: Path) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Sample 3: Table with missing / empty cells across rows."""
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = 900, 500
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = get_font(24)

    grid = [
        ["Student", "Midterm", "Project", "Final"],
        ["Lucas", "88", "92", "95"],
        ["Sophia", "74", "", "82"],       # Project missing
        ["Mason", "91", "85", ""],        # Final missing
        ["Emma", "", "90", "88"],         # Midterm missing
    ]

    col_x = [80, 300, 520, 720]
    row_y = [70, 160, 250, 340, 420]

    for r_idx in range(5):
        for c_idx in range(4):
            text = grid[r_idx][c_idx]
            if text:
                draw.text((col_x[c_idx], row_y[r_idx]), text, font=font, fill=(20, 25, 40))

    img_path = out_dir / "sample_empty_cells.png"
    img.save(img_path)

    gray = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
    _, bin_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    inv_bin = cv2.bitwise_not(bin_img)

    meta = {
        "name": "Sample 3: Table with Missing / Empty Cells",
        "expected_rows": 5,
        "expected_cols": 4,
        "col_x": col_x,
        "row_y": row_y,
        "grid": grid,
    }
    return inv_bin, meta


def create_sample_wide_heading(out_dir: Path) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Sample 4: Table with mixed numerical/text and wide spanning heading."""
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = 920, 520
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = get_font(23)
    title_font = get_font(28)

    title = "Hardware Inventory Status"
    draw.text((120, 40), title, font=title_font, fill=(15, 20, 40))

    grid = [
        ["Code", "Description", "Stock", "Price"],
        ["HW101", "USB Cable", "450", "$4.99"],
        ["HW205", "Mouse Pad", "85", "$14.50"],
        ["HW309", "Key Switch", "30", "$69.00"],
    ]

    col_x = [80, 260, 520, 720]
    row_y = [140, 220, 300, 380]

    for r_idx in range(4):
        for c_idx in range(4):
            text = grid[r_idx][c_idx]
            draw.text((col_x[c_idx], row_y[r_idx]), text, font=font, fill=(25, 25, 45))

    img_path = out_dir / "sample_wide_heading.png"
    img.save(img_path)

    gray = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
    _, bin_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    inv_bin = cv2.bitwise_not(bin_img)

    meta = {
        "name": "Sample 4: Wide Heading & Mixed Columns",
        "expected_rows": 5,  # 1 heading row + 4 table rows
        "expected_cols": 4,
        "grid": [[title, "", "", ""]] + grid,
    }
    return inv_bin, meta


def create_sample_irregular_spacing(out_dir: Path) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Sample 5: Irregular handwriting spacing and slight vertical baseline jitter."""
    out_dir.mkdir(parents=True, exist_ok=True)
    w, h = 900, 460
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = get_font(23)

    grid = [
        ["Task", "Owner", "Priority", "Status"],
        ["Backend API", "Alex", "High", "Done"],
        ["UI Layout", "Maria", "Medium", "Active"],
        ["Deploy Script", "Chris", "Low", "Review"],
    ]

    base_x = [70, 300, 520, 710]
    base_y = [70, 160, 250, 340]

    # Add realistic jitter
    np.random.seed(42)
    for r_idx in range(4):
        for c_idx in range(4):
            text = grid[r_idx][c_idx]
            jx = int(np.random.uniform(-8, 8))
            jy = int(np.random.uniform(-4, 4))
            draw.text((base_x[c_idx] + jx, base_y[r_idx] + jy), text, font=font, fill=(30, 30, 50))

    img_path = out_dir / "sample_irregular.png"
    img.save(img_path)

    gray = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
    _, bin_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    inv_bin = cv2.bitwise_not(bin_img)

    meta = {
        "name": "Sample 5: Irregular Handwriting Spacing",
        "expected_rows": 4,
        "expected_cols": 4,
        "grid": grid,
    }
    return inv_bin, meta


def evaluate_sample(
    inv_bin: np.ndarray,
    meta: Dict[str, Any],
) -> Dict[str, Any]:
    """Run reconstructor and measure accuracy metrics."""
    reconstructor = UnruledTableReconstructor()

    t0 = time.perf_counter()
    layout = reconstructor.reconstruct(inv_bin)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    exp_rows = meta["expected_rows"]
    exp_cols = meta["expected_cols"]

    det_rows = layout.num_rows
    det_cols = layout.num_cols

    row_correct = (det_rows == exp_rows)
    col_correct = (det_cols == exp_cols)

    matrix = layout.to_matrix()
    cells_wrong_col = 0
    missing_cells = 0
    extra_cells = 0

    # If rows or cols mismatch, compute difference
    if det_rows < exp_rows:
        missing_cells += (exp_rows - det_rows) * exp_cols
    elif det_rows > exp_rows:
        extra_cells += (det_rows - exp_rows) * det_cols

    if det_cols < exp_cols:
        missing_cells += exp_rows * (exp_cols - det_cols)
    elif det_cols > exp_cols:
        extra_cells += exp_rows * (det_cols - exp_cols)

    # Check cell column placement
    if "col_x" in meta:
        exp_col_x = meta["col_x"]
        for r_idx in range(min(exp_rows, det_rows)):
            for c_idx in range(min(exp_cols, det_cols)):
                cell = matrix[r_idx][c_idx]
                if cell and not cell.is_empty:
                    expected_x = exp_col_x[c_idx]
                    # Allowed deviation up to 90px
                    if abs(cell.bbox.x - expected_x) > 90:
                        cells_wrong_col += 1

    return {
        "name": meta["name"],
        "expected_rows": exp_rows,
        "detected_rows": det_rows,
        "rows_correct": row_correct,
        "expected_cols": exp_cols,
        "detected_cols": det_cols,
        "cols_correct": col_correct,
        "cells_wrong_col": cells_wrong_col,
        "missing_cells": missing_cells,
        "extra_cells": extra_cells,
        "total_cells": len(layout.cells),
        "processing_time_ms": round(elapsed_ms, 2),
    }


def main():
    out_dir = Path("benchmark/dataset/unruled_eval_samples")
    out_dir.mkdir(parents=True, exist_ok=True)

    samples = []

    # 1. Test Case 2 (from benchmark dataset)
    case2_path = Path("benchmark/dataset/case2_unruled_aligned/image.png")
    if case2_path.exists():
        gray = cv2.imread(str(case2_path), cv2.IMREAD_GRAYSCALE)
        _, bin_img = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
        inv2 = cv2.bitwise_not(bin_img)
        meta2 = {
            "name": "Test Case 2: Aligned Staff Directory",
            "expected_rows": 4,
            "expected_cols": 4,
            "col_x": [80, 280, 520, 720],
        }
        samples.append((inv2, meta2))

    # 2. Multi-word values
    inv_mw, meta_mw = create_sample_multi_word(out_dir)
    samples.append((inv_mw, meta_mw))

    # 3. Missing / empty cells
    inv_ec, meta_ec = create_sample_empty_cells(out_dir)
    samples.append((inv_ec, meta_ec))

    # 4. Wide heading
    inv_wh, meta_wh = create_sample_wide_heading(out_dir)
    samples.append((inv_wh, meta_wh))

    # 5. Irregular spacing
    inv_irr, meta_irr = create_sample_irregular_spacing(out_dir)
    samples.append((inv_irr, meta_irr))

    print("\n=======================================================")
    print("PHASE 8C: UNRULED TABLE RECONSTRUCTION BENCHMARK REPORT")
    print("=======================================================\n")

    results = []
    for inv, meta in samples:
        res = evaluate_sample(inv, meta)
        results.append(res)
        print(f"Sample: {res['name']}")
        print(f"  Rows: {res['detected_rows']}/{res['expected_rows']} ({'PASS' if res['rows_correct'] else 'FAIL'})")
        print(f"  Cols: {res['detected_cols']}/{res['expected_cols']} ({'PASS' if res['cols_correct'] else 'FAIL'})")
        print(f"  Cells Assigned to Wrong Columns: {res['cells_wrong_col']}")
        print(f"  Missing Cells: {res['missing_cells']}")
        print(f"  Extra Cells: {res['extra_cells']}")
        print(f"  Processing Time: {res['processing_time_ms']} ms")
        print("-------------------------------------------------------")

    # Overall Summary
    total_samples = len(results)
    row_acc = sum(1 for r in results if r["rows_correct"]) / total_samples * 100
    col_acc = sum(1 for r in results if r["cols_correct"]) / total_samples * 100
    total_wrong = sum(r["cells_wrong_col"] for r in results)
    total_missing = sum(r["missing_cells"] for r in results)
    total_extra = sum(r["extra_cells"] for r in results)
    avg_time = sum(r["processing_time_ms"] for r in results) / total_samples

    print("\nSUMMARY METRICS:")
    print(f"  Total Test Samples Evaluated: {total_samples}")
    print(f"  Row Reconstruction Accuracy: {row_acc:.1f}% ({sum(1 for r in results if r['rows_correct'])}/{total_samples})")
    print(f"  Column Detection Accuracy:   {col_acc:.1f}% ({sum(1 for r in results if r['cols_correct'])}/{total_samples})")
    print(f"  Cells Assigned to Wrong Col: {total_wrong}")
    print(f"  Missing Cells:               {total_missing}")
    print(f"  Extra Cells:                 {total_extra}")
    print(f"  Average Processing Time:     {avg_time:.2f} ms")
    print("=======================================================\n")

    # Save results as JSON
    results_path = Path("benchmark/results/unruled_reconstruction_results.json")
    results_path.parent.mkdir(parents=True, exist_ok=True)
    with open(results_path, "w", encoding="utf-8") as f:
        json.dump({
            "phase": "8C",
            "summary": {
                "total_samples": total_samples,
                "row_accuracy_pct": row_acc,
                "column_accuracy_pct": col_acc,
                "cells_assigned_wrong_col": total_wrong,
                "missing_cells": total_missing,
                "extra_cells": total_extra,
                "avg_processing_time_ms": round(avg_time, 2),
            },
            "samples": results,
        }, f, indent=2)
    print(f"Saved benchmark results to {results_path}")


if __name__ == "__main__":
    main()
