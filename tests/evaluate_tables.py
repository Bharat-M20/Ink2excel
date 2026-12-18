"""Comprehensive evaluation script for Phase 5 Table Reconstruction Engine.

Tests table boundary detection, line extraction, cell segmentation, and
structured table reconstruction across multiple ruled and unruled handwritten documents.
"""

import sys
import time
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ink2excel.core.preprocessing import preprocess_image
from ink2excel.core.table_detection import TableDetector
from ink2excel.core.table_reconstruction import TableReconstructionEngine
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService


def create_ruled_table_1() -> Path:
    """Create a 3x3 ruled expense table with visible borders and handwriting."""
    w, h = 800, 500
    img = Image.new("RGB", (w, h), color=(252, 252, 250))
    d = ImageDraw.Draw(img)

    # Outer table rectangle: (60, 60) to (740, 420)
    d.rectangle([60, 60, 740, 420], outline=(40, 40, 40), width=3)

    # Horizontal ruled lines
    d.line([60, 180, 740, 180], fill=(50, 50, 50), width=2)
    d.line([60, 300, 740, 300], fill=(50, 50, 50), width=2)

    # Vertical ruled lines
    d.line([280, 60, 280, 420], fill=(50, 50, 50), width=2)
    d.line([500, 60, 500, 420], fill=(50, 50, 50), width=2)

    # Handwritten entries
    # Row 0: Headers
    d.text((120, 105), "Item", fill=(30, 30, 40))
    d.text((360, 105), "Qty", fill=(30, 30, 40))
    d.text((580, 105), "Cost", fill=(30, 30, 40))

    # Row 1
    d.text((120, 225), "Pen", fill=(20, 20, 60))
    d.text((370, 225), "10", fill=(20, 20, 60))
    d.text((590, 225), "50", fill=(20, 20, 60))

    # Row 2
    d.text((115, 345), "Book", fill=(25, 25, 45))
    d.text((375, 345), "2", fill=(25, 25, 45))
    d.text((585, 345), "240", fill=(25, 25, 45))

    out_path = PROJECT_ROOT / "tests" / "sample_ruled_table_1.png"
    img.save(out_path)
    return out_path


def create_ruled_table_with_blanks() -> Path:
    """Create a 3x3 ruled table with intentional empty cells."""
    w, h = 800, 500
    img = Image.new("RGB", (w, h), color=(250, 250, 248))
    d = ImageDraw.Draw(img)

    # Outer table border
    d.rectangle([60, 60, 740, 420], outline=(35, 35, 35), width=3)
    d.line([60, 180, 740, 180], fill=(50, 50, 50), width=2)
    d.line([60, 300, 740, 300], fill=(50, 50, 50), width=2)

    d.line([280, 60, 280, 420], fill=(50, 50, 50), width=2)
    d.line([520, 60, 520, 420], fill=(50, 50, 50), width=2)

    # Row 0
    d.text((120, 105), "Name", fill=(20, 20, 30))
    d.text((350, 105), "Phone", fill=(20, 20, 30))
    d.text((590, 105), "Status", fill=(20, 20, 30))

    # Row 1 (all filled)
    d.text((120, 225), "Alex", fill=(30, 20, 50))
    d.text((350, 225), "98765", fill=(30, 20, 50))
    d.text((590, 225), "Paid", fill=(30, 20, 50))

    # Row 2 (middle cell Phone is BLANK)
    d.text((120, 345), "Sam", fill=(30, 20, 50))
    # Middle is intentionally left blank!
    d.text((590, 345), "Due", fill=(30, 20, 50))

    out_path = PROJECT_ROOT / "tests" / "sample_ruled_blanks.png"
    img.save(out_path)
    return out_path


def create_unruled_table() -> Path:
    """Create an unruled table with column alignments and no border lines."""
    w, h = 800, 500
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    d = ImageDraw.Draw(img)

    # Row 0
    d.text((100, 100), "City", fill=(20, 20, 40))
    d.text((350, 100), "State", fill=(20, 20, 40))
    d.text((580, 100), "Zip", fill=(20, 20, 40))

    # Row 1
    d.text((95, 200), "Dallas", fill=(30, 20, 50))
    d.text((360, 200), "TX", fill=(30, 20, 50))
    d.text((570, 200), "75001", fill=(30, 20, 50))

    # Row 2
    d.text((98, 300), "Miami", fill=(25, 25, 45))
    d.text((360, 300), "FL", fill=(25, 25, 45))
    d.text((570, 300), "33101", fill=(25, 25, 45))

    out_path = PROJECT_ROOT / "tests" / "sample_unruled_table.png"
    img.save(out_path)
    return out_path


def evaluate_table_reconstruction():
    print("=" * 70)
    print("PHASE 5: EVALUATION OF TABLE RECONSTRUCTION ENGINE")
    print("=" * 70)

    # Initialize shared recognition service & engine
    rec_service = HandwritingRecognitionService()
    engine = TableReconstructionEngine(recognition_service=rec_service)

    test_cases = [
        ("Test 1: Standard Ruled Table", create_ruled_table_1()),
        ("Test 2: Ruled Table with Empty Cells", create_ruled_table_with_blanks()),
        ("Test 3: Unruled Table (No Border Lines)", create_unruled_table()),
    ]

    for label, img_path in test_cases:
        print(f"\n--- Running: {label} ---")
        t0 = time.time()

        # Step 1: Preprocessing
        prep = preprocess_image(img_path)

        # Step 2: Table Reconstruction
        table = engine.reconstruct_table(prep)
        dt = time.time() - t0

        print(f"Elapsed Time : {dt:.2f}s")
        print(f"Detected Mode: {table.mode.upper()}")
        print(f"Grid Size    : {table.num_rows} rows × {table.num_cols} columns")
        print(f"Total Cells  : {table.num_rows * table.num_cols}")
        print(f"Uncertain    : {len(table.uncertain_cells)} cell(s)")
        print("\nStructured Markdown Table Output:")
        print(table.to_markdown())
        print("-" * 50)


if __name__ == "__main__":
    evaluate_table_reconstruction()
