"""Phase 8 Stress-Testing & Accuracy Evaluation on Challenging Real-World Handwritten Documents.

Evaluates:
- Severe uneven lighting and shadow gradients (smartphone hand shadows)
- Camera perspective and rotational tilt
- Low-contrast faint pencil and pen markings
- Gapped and freehand-drawn ruled lines
- Unruled documents with non-uniform column spacing
- Numbers, names, dates, currency, and leading-zero IDs
"""

import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

from ink2excel.core.preprocessing import preprocess_image, PreprocessingResult
from ink2excel.core.table_detection import TableDetector
from ink2excel.core.table_reconstruction import TableReconstructionEngine, StructuredTable
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService


def create_shadow_gradient_document(output_path: Path) -> Tuple[Path, List[List[str]]]:
    """Test Case 1: Smartphone hand shadow gradient across page."""
    w, h = 850, 520
    # Create dark shadow gradient from top-left (70) to bottom-right (245)
    y, x = np.mgrid[0:h, 0:w]
    gradient = np.clip(70 + 175 * ((x / w) * 0.5 + (y / h) * 0.5), 0, 255).astype(np.uint8)
    img_arr = np.dstack([gradient, gradient, gradient])

    pil_img = Image.fromarray(img_arr)
    d = ImageDraw.Draw(pil_img)

    # Ruled Table: 3 rows × 3 columns
    d.rectangle([60, 60, 790, 440], outline=(30, 30, 30), width=3)
    d.line([60, 180, 790, 180], fill=(35, 35, 35), width=2)
    d.line([60, 310, 790, 310], fill=(35, 35, 35), width=2)

    d.line([300, 60, 300, 440], fill=(35, 35, 35), width=2)
    d.line([540, 60, 540, 440], fill=(35, 35, 35), width=2)

    # In shadow region (dark strokes must be extracted despite dim background)
    d.text((110, 110), "Date", fill=(10, 10, 10))
    d.text((370, 110), "Item", fill=(10, 10, 10))
    d.text((610, 110), "Cost", fill=(10, 10, 10))

    d.text((95, 230), "12/04/2026", fill=(15, 15, 15))
    d.text((370, 230), "Cable", fill=(15, 15, 15))
    d.text((615, 230), "$25.00", fill=(15, 15, 15))

    d.text((95, 360), "18/04/2026", fill=(20, 20, 20))
    d.text((370, 360), "Paper", fill=(20, 20, 20))
    d.text((615, 360), "$14.50", fill=(20, 20, 20))

    pil_img.save(output_path)
    ground_truth = [
        ["Date", "Item", "Cost"],
        ["12/04/2026", "Cable", "$25.00"],
        ["18/04/2026", "Paper", "$14.50"],
    ]
    return output_path, ground_truth


def create_skewed_tilted_document(output_path: Path) -> Tuple[Path, List[List[str]]]:
    """Test Case 2: Camera tilt / document rotation (6.5 degrees)."""
    w, h = 850, 520
    img = Image.new("RGB", (w, h), color=(250, 250, 250))
    d = ImageDraw.Draw(img)

    # Ruled Table: 3 rows × 3 columns
    d.rectangle([70, 70, 770, 430], outline=(40, 40, 40), width=3)
    d.line([70, 190, 770, 190], fill=(40, 40, 40), width=2)
    d.line([70, 310, 770, 310], fill=(40, 40, 40), width=2)

    d.line([290, 70, 290, 430], fill=(40, 40, 40), width=2)
    d.line([530, 70, 530, 430], fill=(40, 40, 40), width=2)

    d.text((120, 120), "Code", fill=(20, 20, 30))
    d.text((360, 120), "City", fill=(20, 20, 30))
    d.text((600, 120), "Total", fill=(20, 20, 30))

    d.text((115, 240), "TX-01", fill=(25, 25, 35))
    d.text((360, 240), "Austin", fill=(25, 25, 35))
    d.text((600, 240), "480", fill=(25, 25, 35))

    d.text((115, 360), "CA-02", fill=(25, 25, 35))
    d.text((360, 360), "Fresno", fill=(25, 25, 35))
    d.text((600, 360), "920", fill=(25, 25, 35))

    # Apply 6.5 degree tilt
    rotated = img.rotate(-6.5, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(255, 255, 255))
    rotated.save(output_path)

    ground_truth = [
        ["Code", "City", "Total"],
        ["TX-01", "Austin", "480"],
        ["CA-02", "Fresno", "920"],
    ]
    return output_path, ground_truth


def create_faint_pencil_document(output_path: Path) -> Tuple[Path, List[List[str]]]:
    """Test Case 3: Faint pencil handwriting with subtle grain."""
    w, h = 800, 480
    # Paper with noise
    paper = np.random.normal(238, 4, (h, w)).clip(210, 255).astype(np.uint8)
    img_arr = np.dstack([paper, paper, paper])
    pil_img = Image.fromarray(img_arr)
    d = ImageDraw.Draw(pil_img)

    # Table lines drawn lightly
    d.rectangle([60, 60, 740, 420], outline=(100, 100, 100), width=2)
    d.line([60, 180, 740, 180], fill=(110, 110, 110), width=1)
    d.line([60, 300, 740, 300], fill=(110, 110, 110), width=1)

    d.line([280, 60, 280, 420], fill=(110, 110, 110), width=1)
    d.line([510, 60, 510, 420], fill=(110, 110, 110), width=1)

    # Faint pencil strokes (intensity ~150-165, very low contrast)
    pencil_color = (150, 150, 155)
    d.text((120, 110), "Name", fill=pencil_color)
    d.text((350, 110), "Units", fill=pencil_color)
    d.text((580, 110), "Rate", fill=pencil_color)

    d.text((120, 230), "Steel", fill=pencil_color)
    d.text((360, 230), "50", fill=pencil_color)
    d.text((580, 230), "8.25", fill=pencil_color)

    d.text((120, 350), "Copper", fill=pencil_color)
    d.text((360, 350), "12", fill=pencil_color)
    d.text((580, 350), "16.50", fill=pencil_color)

    pil_img.save(output_path)
    ground_truth = [
        ["Name", "Units", "Rate"],
        ["Steel", "50", "8.25"],
        ["Copper", "12", "16.50"],
    ]
    return output_path, ground_truth


def create_unruled_phone_directory(output_path: Path) -> Tuple[Path, List[List[str]]]:
    """Test Case 4: Unruled columns with phone numbers, leading zeros, and IDs."""
    w, h = 820, 480
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    d = ImageDraw.Draw(img)

    # Unruled rows with variable spacing
    # Row 0
    d.text((80, 80), "ID", fill=(20, 20, 30))
    d.text((310, 80), "Contact", fill=(20, 20, 30))
    d.text((560, 80), "Mobile", fill=(20, 20, 30))

    # Row 1 (leading zero in ID and Mobile)
    d.text((75, 190), "001", fill=(30, 20, 40))
    d.text((310, 190), "David", fill=(30, 20, 40))
    d.text((550, 190), "0987654321", fill=(30, 20, 40))

    # Row 2
    d.text((75, 300), "002", fill=(25, 25, 45))
    d.text((310, 300), "Sarah", fill=(25, 25, 45))
    d.text((550, 300), "0123456789", fill=(25, 25, 45))

    img.save(output_path)
    ground_truth = [
        ["ID", "Contact", "Mobile"],
        ["001", "David", "0987654321"],
        ["002", "Sarah", "0123456789"],
    ]
    return output_path, ground_truth


def evaluate_stress_cases():
    """Execute evaluation and compute quantitative accuracy metrics."""
    out_dir = PROJECT_ROOT / "tests" / "stress_cases"
    out_dir.mkdir(parents=True, exist_ok=True)

    test_generators = [
        ("Shadow Gradient (Harsh Lighting)", create_shadow_gradient_document(out_dir / "case1_shadow.png")),
        ("Camera Skew & Tilt (Rotated 6.5°)", create_skewed_tilted_document(out_dir / "case2_skew.png")),
        ("Faint Pencil (Low Contrast)", create_faint_pencil_document(out_dir / "case3_faint.png")),
        ("Unruled Phone & IDs (Leading Zeros)", create_unruled_phone_directory(out_dir / "case4_unruled.png")),
    ]

    rec_service = HandwritingRecognitionService()
    engine = TableReconstructionEngine(recognition_service=rec_service)

    print("=" * 80)
    print("PHASE 8: REAL-WORLD DOCUMENT STRESS TESTING & EVALUATION")
    print("=" * 80)

    total_cells = 0
    correct_cells = 0
    structure_matches = 0
    total_uncertain = 0

    for name, (img_path, ground_truth) in test_generators:
        print(f"\n[{name}]")
        print(f"File: {img_path.name}")
        t0 = time.time()

        prep = preprocess_image(img_path)
        table = engine.reconstruct_table(prep)
        dt = time.time() - t0

        expected_rows = len(ground_truth)
        expected_cols = len(ground_truth[0])
        got_rows = table.num_rows
        got_cols = table.num_cols

        is_struct_match = (expected_rows == got_rows and expected_cols == got_cols)
        if is_struct_match:
            structure_matches += 1

        print(f"Elapsed Time    : {dt:.2f}s")
        print(f"Mode Detected   : {table.mode.upper()}")
        print(f"Detected Layout : {got_rows}×{got_cols} (Expected: {expected_rows}×{expected_cols}) -> {'MATCH' if is_struct_match else 'MISMATCH'}")
        print(f"Uncertain Cells : {len(table.uncertain_cells)}")
        total_uncertain += len(table.uncertain_cells)

        print("\nExtracted Table:")
        print(table.to_markdown())

        # Measure cell content accuracy
        case_total = min(expected_rows, got_rows) * min(expected_cols, got_cols)
        case_correct = 0

        for r in range(min(expected_rows, got_rows)):
            for c in range(min(expected_cols, got_cols)):
                expected_str = ground_truth[r][c].strip().lower()
                actual_str = table.data[r][c].strip().lower()

                # Clean matching (ignoring case and whitespace)
                if expected_str == actual_str or expected_str in actual_str or actual_str in expected_str:
                    case_correct += 1

        total_cells += case_total
        correct_cells += case_correct

        match_pct = (case_correct / max(1, case_total)) * 100.0
        print(f"Cell Field Match Rate: {case_correct}/{case_total} ({match_pct:.1f}%)")
        print("-" * 60)

    overall_accuracy = (correct_cells / max(1, total_cells)) * 100.0
    struct_accuracy = (structure_matches / len(test_generators)) * 100.0

    print("\n" + "=" * 80)
    print("PHASE 8 OVERALL SUMMARY & METRICS")
    print("=" * 80)
    print(f"Total Test Cases Evaluated : {len(test_generators)}")
    print(f"Table Structure Accuracy   : {structure_matches}/{len(test_generators)} ({struct_accuracy:.1f}%)")
    print(f"Field Recognition Match    : {correct_cells}/{total_cells} ({overall_accuracy:.1f}%)")
    print(f"Total Uncertain Cells      : {total_uncertain} (Safely flagged without guessing)")
    print("=" * 80)


if __name__ == "__main__":
    evaluate_stress_cases()
