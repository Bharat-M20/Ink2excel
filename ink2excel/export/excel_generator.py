"""Production-quality Excel generator for Ink2Excel using OpenPyXL.

Transforms structured tables into formatted, professional .xlsx spreadsheets:
- Formatted headers with freeze panes and auto-filters
- Auto-adjusted readable column widths
- Full border styling and clean typography
- Preservation of leading zeros, serial numbers, phone numbers, and IDs
- Avoids destructive or incorrect type casting (e.g. date conversion errors)
- Highlighting of uncertain cells for review
- Automatic unique file naming and overwrite prevention in Downloads
"""

import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Union, Dict, Any, Tuple

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from ink2excel.core.table_detection import CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.document_layout import StructuredDocument, DocumentHeading, DocumentFooter
from ink2excel.utils.paths import get_default_output_dir
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()

# Styling constants
FONT_FAMILY = "Segoe UI"
COLOR_HEADER_BG = "F1F5F9"       # Modern light slate gray
COLOR_HEADER_TEXT = "0F172A"     # Deep slate
COLOR_HEADER_BORDER = "CBD5E1"   # Medium slate
COLOR_DATA_BORDER = "E2E8F0"     # Light subtle gray
COLOR_UNCERTAIN_BG = "FEF9C3"    # Subtle pastel yellow for cells needing review
COLOR_UNCERTAIN_BORDER = "FACC15"# Amber border


def get_unique_output_path(
    base_name: Optional[str] = None,
    output_dir: Optional[Path] = None,
    timestamp_format: str = "%Y-%m-%d_%H%M",
) -> Path:
    """
    Generate a non-colliding unique file path in the Downloads folder.
    Never overwrites existing files.

    Example: Converted_2026-11-22_1715.xlsx, Converted_2026-11-22_1715_1.xlsx
    """
    if output_dir is None:
        output_dir = get_default_output_dir()
    else:
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

    if base_name:
        clean_name = Path(base_name).stem
        # Clean illegal filename characters
        clean_name = re.sub(r'[\\/*?:"<>|]', "", clean_name).strip()
        prefix = f"{clean_name}_Converted"
    else:
        timestamp = datetime.now().strftime(timestamp_format)
        prefix = f"Converted_{timestamp}"

    candidate = output_dir / f"{prefix}.xlsx"
    counter = 1
    while candidate.exists():
        candidate = output_dir / f"{prefix}_{counter}.xlsx"
        counter += 1

    return candidate


def sanitize_cell_value(val: Any) -> Tuple[Any, str]:
    """
    Safely determine cell value and number_format without destructive type casting.

    Preserves:
    - Leading zeros in IDs, phone numbers, zip codes (e.g. '01234', '007')
    - Alphanumeric codes and hyphenated numbers (e.g. 'AB-102', '12-34-56')
    - Explicit empty values

    Returns: (sanitized_value, openpyxl_number_format)
    """
    from typing import Tuple

    if val is None:
        return "", "@"

    text = str(val).strip()
    if not text:
        return "", "@"

    # 1. Check for leading zeros: e.g. "0123", "007" (must stay string with '@' format)
    if len(text) > 1 and text.startswith("0") and text.isdigit():
        return text, "@"

    # 2. Check for identifiers with hyphens/slashes/dots: e.g. "12-34", "01/02/2026", "A10"
    if not text.isdigit() and not re.fullmatch(r"^-?\d+(\.\d+)?$", text):
        return text, "@"

    # 3. Pure integers without leading zero: e.g. "42", "1500", "0"
    if text.isdigit() or (text.startswith("-") and text[1:].isdigit()):
        # Avoid overflowing 64-bit int
        if len(text) <= 15:
            return int(text), "#,##0"
        return text, "@"

    # 4. Pure decimals: e.g. "12.50", "-3.14"
    if re.fullmatch(r"^-?\d+\.\d+$", text):
        parts = text.split(".")
        if len(parts[0].lstrip("-")) + len(parts[1]) <= 15:
            return float(text), "#,##0." + "0" * max(2, len(parts[1]))
        return text, "@"

    # Default fallback: safe text
    return text, "@"


class ExcelGenerator:
    """Production Excel spreadsheet exporter with professional styling."""

    def __init__(self, output_dir: Optional[Path] = None) -> None:
        self.output_dir = output_dir or get_default_output_dir()

    def generate_excel(
        self,
        table_input: Union[StructuredDocument, StructuredTable, List[List[str]], List[List[CellInfo]]],
        output_file_path: Optional[Path] = None,
        base_name: Optional[str] = None,
        sheet_title: str = "Extracted Table",
        highlight_uncertain: bool = True,
    ) -> Path:
        """
        Convert structured table data or structured document into a genuine, formatted .xlsx file.

        Args:
            table_input: StructuredDocument, StructuredTable, or 2D list of strings/CellInfo.
            output_file_path: Explicit path. If None, generates unique timestamped filename.
            base_name: Optional prefix used when generating unique filename.
            sheet_title: Name of the active Excel worksheet.
            highlight_uncertain: Whether to highlight uncertain cells in soft yellow.

        Returns:
            Path of the saved .xlsx file.
        """
        # 1. Resolve output path
        if output_file_path is None:
            target_path = get_unique_output_path(base_name=base_name, output_dir=self.output_dir)
        else:
            target_path = Path(output_file_path)
            if target_path.exists():
                raise FileExistsError(
                    f"Refusing to overwrite existing file without confirmation: {target_path}"
                )
            target_path.parent.mkdir(parents=True, exist_ok=True)

        # 2. Extract matrix data and semantic metadata
        matrix: List[List[CellInfo]] = []
        has_headers = getattr(table_input, "mode", None) != "notes"
        is_doc = isinstance(table_input, StructuredDocument)
        is_structured = isinstance(table_input, StructuredTable)

        doc_title: Optional[DocumentHeading] = table_input.title if is_doc else None
        doc_subtitle: Optional[DocumentHeading] = table_input.subtitle if is_doc else None
        doc_notes: List[DocumentFooter] = table_input.notes if is_doc else []
        doc_footer: Optional[DocumentFooter] = table_input.footer if is_doc else None

        if is_doc and table_input.table:
            matrix = table_input.table.cells
        elif is_structured:
            matrix = table_input.cells
        elif isinstance(table_input, list):
            for r_idx, row in enumerate(table_input):
                row_cells = []
                for c_idx, item in enumerate(row):
                    if isinstance(item, CellInfo):
                        row_cells.append(item)
                    else:
                        row_cells.append(
                            CellInfo(
                                row_idx=r_idx,
                                col_idx=c_idx,
                                bbox=None, # type: ignore
                                text=str(item) if item is not None else "",
                                is_empty=not bool(item),
                            )
                        )
                matrix.append(row_cells)

        if not matrix:
            # Handle empty table
            matrix = [[CellInfo(row_idx=0, col_idx=0, bbox=None, text="Empty Table")]] # type: ignore

        num_rows = len(matrix)
        num_cols = max(len(row) for row in matrix) if num_rows > 0 else 1

        # 3. Create OpenPyXL workbook
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet_title
        ws.views.sheetView[0].showGridLines = True

        # Styles definition
        font_header = Font(name=FONT_FAMILY, size=11, bold=True, color=COLOR_HEADER_TEXT)
        fill_header = PatternFill(start_color=COLOR_HEADER_BG, end_color=COLOR_HEADER_BG, fill_type="solid")
        align_header = Alignment(horizontal="center", vertical="center", wrap_text=True)

        border_header = Border(
            left=Side(style="thin", color=COLOR_HEADER_BORDER),
            right=Side(style="thin", color=COLOR_HEADER_BORDER),
            top=Side(style="medium", color=COLOR_HEADER_BORDER),
            bottom=Side(style="medium", color=COLOR_HEADER_BORDER),
        )

        font_data = Font(name=FONT_FAMILY, size=10, color="1E293B")
        border_data = Border(
            left=Side(style="thin", color=COLOR_DATA_BORDER),
            right=Side(style="thin", color=COLOR_DATA_BORDER),
            top=Side(style="thin", color=COLOR_DATA_BORDER),
            bottom=Side(style="thin", color=COLOR_DATA_BORDER),
        )
        fill_uncertain = PatternFill(
            start_color=COLOR_UNCERTAIN_BG,
            end_color=COLOR_UNCERTAIN_BG,
            fill_type="solid",
        )
        border_uncertain = Border(
            left=Side(style="thin", color=COLOR_UNCERTAIN_BORDER),
            right=Side(style="thin", color=COLOR_UNCERTAIN_BORDER),
            top=Side(style="thin", color=COLOR_UNCERTAIN_BORDER),
            bottom=Side(style="thin", color=COLOR_UNCERTAIN_BORDER),
        )

        align_left = Alignment(horizontal="left", vertical="center")
        align_right = Alignment(horizontal="right", vertical="center")
        align_center = Alignment(horizontal="center", vertical="center")

        col_max_lengths: Dict[int, int] = {c: 10 for c in range(1, num_cols + 1)}

        current_row = 1
        has_heading = doc_title is not None and bool(doc_title.text)

        # 4. Populate Document Title & Subtitle if detected
        if has_heading and doc_title:
            ws.cell(row=current_row, column=1, value=doc_title.text)
            ws.row_dimensions[current_row].height = 32
            t_cell = ws.cell(row=current_row, column=1)
            t_cell.data_type = "s"
            t_cell.font = Font(name=FONT_FAMILY, size=14, bold=True, color="1E3A8A")
            t_cell.alignment = Alignment(horizontal="left", vertical="center")
            if highlight_uncertain and doc_title.is_uncertain:
                t_cell.fill = fill_uncertain
                t_cell.border = border_uncertain
            current_row += 1

            if doc_subtitle is not None and bool(doc_subtitle.text):
                ws.cell(row=current_row, column=1, value=doc_subtitle.text)
                ws.row_dimensions[current_row].height = 20
                s_cell = ws.cell(row=current_row, column=1)
                s_cell.data_type = "s"
                s_cell.font = Font(name=FONT_FAMILY, size=10, italic=True, color="64748B")
                s_cell.alignment = Alignment(horizontal="left", vertical="center")
                if highlight_uncertain and doc_subtitle.is_uncertain:
                    s_cell.fill = fill_uncertain
                    s_cell.border = border_uncertain
                current_row += 1

            # Separator blank row
            ws.row_dimensions[current_row].height = 12
            current_row += 1

        table_start_row = current_row

        # 5. Populate table rows
        for r_idx, row in enumerate(matrix):
            excel_row = table_start_row + r_idx
            ws.row_dimensions[excel_row].height = 26 if r_idx == 0 else 22

            for c_idx in range(num_cols):
                excel_col = c_idx + 1
                cell_obj = row[c_idx] if c_idx < len(row) else None
                cell_text = cell_obj.text if cell_obj else ""
                is_uncertain = cell_obj.is_uncertain if cell_obj else False
                is_empty = cell_obj.is_empty if cell_obj else True

                excel_cell = ws.cell(row=excel_row, column=excel_col)

                if is_empty or not cell_text:
                    excel_cell.value = None
                    excel_cell.border = border_header if r_idx == 0 else border_data
                    continue

                val, num_format = sanitize_cell_value(cell_text)
                excel_cell.value = val
                if isinstance(val, str):
                    # OCR results and user edits are literal data, including leading "=".
                    excel_cell.data_type = "s"
                excel_cell.number_format = num_format

                # Track column width
                str_len = len(str(val))
                col_max_lengths[excel_col] = max(col_max_lengths[excel_col], str_len)

                # Format Header Row
                if r_idx == 0 and has_headers:
                    excel_cell.font = font_header
                    excel_cell.fill = fill_uncertain if highlight_uncertain and is_uncertain else fill_header
                    excel_cell.alignment = align_header
                    excel_cell.border = border_header

                # Format Data Rows
                else:
                    excel_cell.font = font_data
                    if highlight_uncertain and is_uncertain:
                        excel_cell.fill = fill_uncertain
                        excel_cell.border = border_uncertain
                    else:
                        excel_cell.border = border_data

                    # Alignment and formatting based on semantic data type (Phase 8H)
                    cell_type = getattr(cell_obj, "semantic_type", "") if cell_obj else ""
                    if cell_type in ("amount", "quantity") or isinstance(val, (int, float)):
                        excel_cell.alignment = align_right
                    elif cell_type in ("date", "status", "phone", "percentage"):
                        excel_cell.alignment = align_center
                    elif cell_type == "identifier":
                        excel_cell.alignment = align_center
                    elif str(val).isdigit():
                        excel_cell.alignment = align_center
                    else:
                        excel_cell.alignment = align_left

        # 6. Set auto-adjusted readable column widths (min 12, max 50)
        for col_idx, max_len in col_max_lengths.items():
            col_letter = get_column_letter(col_idx)
            adjusted_width = min(50, max(12, max_len + 4))
            ws.column_dimensions[col_letter].width = adjusted_width

        # 7. Freeze header row if more than 1 row exists
        if has_headers and num_rows > 1:
            ws.freeze_panes = f"A{table_start_row + 1}"

        # 8. Add auto-filter to header row if multiple rows exist
        last_table_row = table_start_row + num_rows - 1
        if has_headers and num_rows > 1 and num_cols > 0:
            last_col_letter = get_column_letter(num_cols)
            ws.auto_filter.ref = f"A{table_start_row}:{last_col_letter}{last_table_row}"

        # 9. Format Totals and Notes below the table
        current_footer_row = last_table_row + 1
        if doc_footer is not None and bool(doc_footer.text):
            ws.row_dimensions[current_footer_row].height = 24
            f_cell = ws.cell(row=current_footer_row, column=1, value=doc_footer.text)
            f_cell.data_type = "s"
            f_cell.font = Font(name=FONT_FAMILY, size=10, bold=True, color="0F172A")
            f_cell.border = Border(
                top=Side(style="thin", color=COLOR_HEADER_BORDER),
                bottom=Side(style="double", color="0F172A"),
            )
            if highlight_uncertain and doc_footer.is_uncertain:
                f_cell.fill = fill_uncertain
                f_cell.border = border_uncertain
            current_footer_row += 1

        if doc_notes:
            current_footer_row += 1
            for note in doc_notes:
                if not note.text:
                    continue
                ws.row_dimensions[current_footer_row].height = 20
                n_cell = ws.cell(row=current_footer_row, column=1, value=note.text)
                n_cell.data_type = "s"
                n_cell.font = Font(name=FONT_FAMILY, size=9, italic=True, color="64748B")
                n_cell.alignment = Alignment(horizontal="left", vertical="center")
                if highlight_uncertain and note.is_uncertain:
                    n_cell.fill = fill_uncertain
                    n_cell.border = border_uncertain
                current_footer_row += 1

        # 10. Save workbook
        wb.save(target_path)
        logger.info("Successfully exported genuine Excel file to: %s", target_path)
        return target_path
