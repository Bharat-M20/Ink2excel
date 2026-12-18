"""Benchmark dataset generator for Ink2Excel OCR & Table Reconstruction.

Generates:
1. case1_clear_ruled: Crisp borders, clean inventory rows.
2. case2_unruled_aligned: Unruled staff directory relying on whitespace column alignment.
3. case3_financial_records: Table containing dates, decimals, currency, and status values.
4. case4_difficult_handwriting: Challenging handwriting with irregular spacing, alphanumeric codes, and leading zeros.

Each test case generates:
- image.png
- ground_truth.json
- expected.xlsx
"""

import json
from pathlib import Path
from typing import List, Dict, Any, Tuple
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATASET_ROOT = PROJECT_ROOT / "benchmark" / "dataset"


def get_handwriting_font(size: int = 24, font_type: str = "inkfree") -> ImageFont.ImageFont:
    """Retrieve suitable handwriting TrueType font with fallbacks."""
    candidates = []
    if font_type == "script":
        candidates = ["segoesc.ttf", "FRSCRIPT.TTF", "SCRIPTBL.TTF", "Inkfree.ttf", "comic.ttf", "arial.ttf"]
    else:
        candidates = ["Inkfree.ttf", "LHANDW.TTF", "comic.ttf", "segoesc.ttf", "arial.ttf"]

    for name in candidates:
        font_path = Path("C:/Windows/Fonts") / name
        if font_path.exists():
            try:
                return ImageFont.truetype(str(font_path), size)
            except Exception:
                continue
    return ImageFont.load_default()


def save_expected_excel(grid: List[List[str]], output_path: Path) -> None:
    """Generate properly styled reference XLSX file for ground truth."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"

    header_font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    data_font = Font(name="Segoe UI", size=10, bold=False, color="1F2937")
    data_alignment = Alignment(horizontal="left", vertical="center")

    thin_border = Border(
        left=Side(style="thin", color="D1D5DB"),
        right=Side(style="thin", color="D1D5DB"),
        top=Side(style="thin", color="D1D5DB"),
        bottom=Side(style="thin", color="D1D5DB"),
    )

    for r_idx, row in enumerate(grid, start=1):
        for c_idx, val in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx)
            cell.number_format = "@"  # Text format preserves leading zeros
            cell.value = str(val)
            cell.border = thin_border

            if r_idx == 1:
                cell.font = header_font
                cell.fill = header_fill
                cell.alignment = header_alignment
            else:
                cell.font = data_font
                cell.alignment = data_alignment

    # Auto-adjust column widths
    for col in ws.columns:
        max_len = max(len(str(cell.value or "")) for cell in col)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(output_path)


def generate_case1_clear_ruled(case_dir: Path) -> Dict[str, Any]:
    """Test Case 1: Clear ruled table."""
    case_dir.mkdir(parents=True, exist_ok=True)
    w, h = 900, 560
    # Clean paper background with subtle warmth
    img = Image.new("RGB", (w, h), color=(253, 253, 250))
    d = ImageDraw.Draw(img)
    font = get_handwriting_font(26, "inkfree")

    grid = [
        ["Item", "Qty", "Price", "Total"],
        ["Pencil", "20", "1.50", "30.00"],
        ["Notebook", "5", "4.00", "20.00"],
        ["Eraser", "10", "0.75", "7.50"],
    ]

    # Draw ruled grid
    x_coords = [60, 260, 440, 640, 840]
    y_coords = [60, 170, 280, 390, 500]

    # Outer border
    d.rectangle([x_coords[0], y_coords[0], x_coords[-1], y_coords[-1]], outline=(35, 35, 45), width=3)

    # Horizontal lines
    for y in y_coords[1:-1]:
        d.line([x_coords[0], y, x_coords[-1], y], fill=(45, 45, 55), width=2)

    # Vertical lines
    for x in x_coords[1:-1]:
        d.line([x, y_coords[0], x, y_coords[-1]], fill=(45, 45, 55), width=2)

    # Draw text centered in cells
    for r in range(4):
        for c in range(4):
            text = grid[r][c]
            cell_x = x_coords[c] + 25
            cell_y = y_coords[r] + 35
            # Ink color with slight realistic variation
            ink_color = (20, 25, 45) if r == 0 else (25, 30, 60)
            d.text((cell_x, cell_y), text, font=font, fill=ink_color)

    img_path = case_dir / "image.png"
    img.save(img_path)

    meta = {
        "id": "case1_clear_ruled",
        "name": "Test Case 1: Clear Ruled Table",
        "description": "Clear ruled table with crisp borders, distinct header row, and clean handwriting.",
        "expected_mode": "ruled",
        "expected_rows": 4,
        "expected_cols": 4,
        "headers": grid[0],
        "grid": grid,
    }
    with open(case_dir / "ground_truth.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    save_expected_excel(grid, case_dir / "expected.xlsx")
    return meta


def generate_case2_unruled_aligned(case_dir: Path) -> Dict[str, Any]:
    """Test Case 2: Unruled table with aligned columns."""
    case_dir.mkdir(parents=True, exist_ok=True)
    w, h = 900, 520
    img = Image.new("RGB", (w, h), color=(255, 255, 255))
    d = ImageDraw.Draw(img)
    font = get_handwriting_font(26, "inkfree")

    grid = [
        ["Name", "Role", "Dept", "Ext"],
        ["Alice", "Lead", "Dev", "401"],
        ["Bob", "Manager", "Sales", "402"],
        ["Charlie", "Analyst", "Ops", "403"],
    ]

    col_x = [80, 280, 520, 720]
    row_y = [80, 180, 280, 380]

    for r in range(4):
        for c in range(4):
            text = grid[r][c]
            d.text((col_x[c], row_y[r]), text, font=font, fill=(20, 20, 35))

    img_path = case_dir / "image.png"
    img.save(img_path)

    meta = {
        "id": "case2_unruled_aligned",
        "name": "Test Case 2: Unruled Aligned Table",
        "description": "Unruled table relying entirely on whitespace column alignment with consistent headers.",
        "expected_mode": "unruled",
        "expected_rows": 4,
        "expected_cols": 4,
        "headers": grid[0],
        "grid": grid,
    }
    with open(case_dir / "ground_truth.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    save_expected_excel(grid, case_dir / "expected.xlsx")
    return meta


def generate_case3_financial_records(case_dir: Path) -> Dict[str, Any]:
    """Test Case 3: Table containing dates, decimals, amounts, and status values."""
    case_dir.mkdir(parents=True, exist_ok=True)
    w, h = 980, 620
    # Paper with subtle shading
    img = Image.new("RGB", (w, h), color=(251, 251, 248))
    d = ImageDraw.Draw(img)
    font = get_handwriting_font(24, "inkfree")

    grid = [
        ["Date", "Description", "Amount", "Tax", "Status"],
        ["15/03/2026", "Consulting", "$1250.50", "125.05", "Paid"],
        ["22/03/2026", "Hardware", "$450.00", "45.00", "Pending"],
        ["05/04/2026", "Software", "$89.99", "9.00", "Paid"],
        ["18/04/2026", "Support", "$320.75", "32.08", "Approved"],
    ]

    x_coords = [50, 220, 460, 640, 780, 930]
    y_coords = [50, 150, 250, 350, 450, 550]

    # Draw ruled grid
    d.rectangle([x_coords[0], y_coords[0], x_coords[-1], y_coords[-1]], outline=(40, 40, 50), width=3)
    for y in y_coords[1:-1]:
        d.line([x_coords[0], y, x_coords[-1], y], fill=(50, 50, 60), width=2)
    for x in x_coords[1:-1]:
        d.line([x, y_coords[0], x, y_coords[-1]], fill=(50, 50, 60), width=2)

    for r in range(5):
        for c in range(5):
            text = grid[r][c]
            cx = x_coords[c] + 15
            cy = y_coords[r] + 30
            ink_color = (15, 20, 40) if r == 0 else (20, 25, 55)
            d.text((cx, cy), text, font=font, fill=ink_color)

    img_path = case_dir / "image.png"
    img.save(img_path)

    meta = {
        "id": "case3_financial_records",
        "name": "Test Case 3: Financial Records Table",
        "description": "Ruled financial table containing dates, multi-digit decimals, currency symbols, and status flags.",
        "expected_mode": "ruled",
        "expected_rows": 5,
        "expected_cols": 5,
        "headers": grid[0],
        "grid": grid,
    }
    with open(case_dir / "ground_truth.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    save_expected_excel(grid, case_dir / "expected.xlsx")
    return meta


def generate_case4_difficult_handwriting(case_dir: Path) -> Dict[str, Any]:
    """Test Case 4: Difficult handwriting, uneven spacing, and mixed numerical/text content."""
    case_dir.mkdir(parents=True, exist_ok=True)
    w, h = 920, 580
    # Paper with light paper grain
    paper = np.random.normal(246, 5, (h, w)).clip(220, 255).astype(np.uint8)
    img_arr = np.dstack([paper, paper, paper])
    img = Image.fromarray(img_arr)
    d = ImageDraw.Draw(img)

    # Use script / cursive font to simulate difficult handwriting
    font = get_handwriting_font(25, "script")

    grid = [
        ["Code", "Batch", "Serial", "Remarks"],
        ["SKU-902B", "Lot 12", "00481", "Urgent"],
        ["A14-X9", "Lot 07", "00923", "Rework"],
        ["Z7-Delta", "Lot 3", "01045", "Passed"],
    ]

    # Slightly irregular/hand-drawn grid coordinates
    x_coords = [60, 280, 480, 680, 860]
    y_coords = [55, 165, 285, 405, 520]

    # Outer border with slight unevenness
    d.rectangle([x_coords[0], y_coords[0], x_coords[-1], y_coords[-1]], outline=(60, 60, 70), width=2)
    for y in y_coords[1:-1]:
        d.line([x_coords[0], y, x_coords[-1], y], fill=(70, 70, 80), width=1)
    for x in x_coords[1:-1]:
        d.line([x, y_coords[0], x, y_coords[-1]], fill=(70, 70, 80), width=1)

    # Draw text with jitter and mixed casing
    for r in range(4):
        for c in range(4):
            text = grid[r][c]
            # Offset jitter
            jitter_x = (r * 3 + c * 2) % 6 - 3
            jitter_y = (c * 3 + r * 2) % 6 - 3
            cx = x_coords[c] + 20 + jitter_x
            cy = y_coords[r] + 32 + jitter_y
            d.text((cx, cy), text, font=font, fill=(35, 30, 45))

    img_path = case_dir / "image.png"
    img.save(img_path)

    meta = {
        "id": "case4_difficult_handwriting",
        "name": "Test Case 4: Difficult Handwriting & Uneven Spacing",
        "description": "Challenging cursive handwriting, irregular cell spacing, leading zeros, and mixed alphanumeric codes.",
        "expected_mode": "ruled",
        "expected_rows": 4,
        "expected_cols": 4,
        "headers": grid[0],
        "grid": grid,
    }
    with open(case_dir / "ground_truth.json", "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    save_expected_excel(grid, case_dir / "expected.xlsx")
    return meta


def generate_all_benchmark_cases() -> List[Dict[str, Any]]:
    """Generate all 4 standard benchmark test cases."""
    print("Generating Benchmark Dataset...")
    c1 = generate_case1_clear_ruled(DATASET_ROOT / "case1_clear_ruled")
    print(f"Generated {c1['id']} -> 4x4 ruled")

    c2 = generate_case2_unruled_aligned(DATASET_ROOT / "case2_unruled_aligned")
    print(f"Generated {c2['id']} -> 4x4 unruled")

    c3 = generate_case3_financial_records(DATASET_ROOT / "case3_financial_records")
    print(f"Generated {c3['id']} -> 5x5 financial")

    c4 = generate_case4_difficult_handwriting(DATASET_ROOT / "case4_difficult_handwriting")
    print(f"Generated {c4['id']} -> 4x4 difficult")

    print(f"All 4 benchmark test cases generated at: {DATASET_ROOT}")
    return [c1, c2, c3, c4]


if __name__ == "__main__":
    generate_all_benchmark_cases()
