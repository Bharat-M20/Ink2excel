"""Table reconstruction engine for converting layout structures and crops into structured 2D tables."""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any, TYPE_CHECKING
import cv2
import numpy as np

from ink2excel.core.table_detection import TableDetector, TableLayout, CellInfo, BoundingBox
from ink2excel.core.preprocessing import PreprocessingResult
from ink2excel.utils.logging_config import setup_logging

if TYPE_CHECKING:
    from ink2excel.core.handwriting_recognition import HandwritingRecognitionService

logger = setup_logging()


def crop_cell_ink(cell_crop: np.ndarray, padding: int = 6) -> np.ndarray:
    """Find the bounding box of actual ink strokes within a cell, isolating it from outer grid lines."""
    if cell_crop.size == 0:
        return cell_crop
    gray = cell_crop if cell_crop.ndim == 2 else cv2.cvtColor(cell_crop, cv2.COLOR_RGB2GRAY)
    median_val = float(np.median(gray))
    ink_mask = (gray < (median_val - 30)).astype(np.uint8) * 255
    contours, _ = cv2.findContours(ink_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return cell_crop
    x1 = min(cv2.boundingRect(c)[0] for c in contours)
    y1 = min(cv2.boundingRect(c)[1] for c in contours)
    x2 = max(cv2.boundingRect(c)[0] + cv2.boundingRect(c)[2] for c in contours)
    y2 = max(cv2.boundingRect(c)[1] + cv2.boundingRect(c)[3] for c in contours)

    h_c, w_c = cell_crop.shape[:2]
    pad_x1 = max(0, x1 - padding)
    pad_y1 = max(0, y1 - padding)
    pad_x2 = min(w_c, x2 + padding)
    pad_y2 = min(h_c, y2 + padding)
    return cell_crop[pad_y1:pad_y2, pad_x1:pad_x2]


@dataclass
class StructuredTable:
    """Structured 2D matrix representing recognized table data and confidence."""
    num_rows: int
    num_cols: int
    mode: str
    cells: List[List[CellInfo]]
    boundary: Optional[BoundingBox] = None

    @property
    def data(self) -> List[List[str]]:
        """Return pure text 2D array [row][col]."""
        return [[c.text for c in row] for row in self.cells]

    @property
    def matrix(self) -> List[List[str]]:
        """Alias returning 2D string matrix."""
        return self.data


    @property
    def uncertain_cells(self) -> List[CellInfo]:
        """List of cells flagged with low confidence or uncertainty."""
        uncertain = []
        for row in self.cells:
            for c in row:
                if c.is_uncertain and not c.is_empty:
                    uncertain.append(c)
        return uncertain

    def to_markdown(self) -> str:
        """Render table as a clean GitHub-flavored markdown table for logging and review."""
        if not self.cells or self.num_rows == 0 or self.num_cols == 0:
            return "_[Empty Table]_"

        # Calculate column widths
        col_widths = [max(4, len(f"Col {c+1}")) for c in range(self.num_cols)]
        for row in self.cells:
            for c_idx, cell in enumerate(row):
                txt = cell.text if cell.text else ""
                if cell.is_uncertain and not cell.is_empty:
                    txt += " (?)"
                col_widths[c_idx] = max(col_widths[c_idx], len(txt))

        lines = []
        # Header (Row 0)
        row0_cells = []
        for c_idx, cell in enumerate(self.cells[0]):
            txt = cell.text if cell.text else f"Col {c_idx+1}"
            if cell.is_uncertain and not cell.is_empty:
                txt += " (?)"
            row0_cells.append(txt.ljust(col_widths[c_idx]))
        lines.append("| " + " | ".join(row0_cells) + " |")

        # Separator
        seps = ["-" * w for w in col_widths]
        lines.append("| " + " | ".join(seps) + " |")

        # Data Rows (Row 1..N)
        for r_idx in range(1, self.num_rows):
            row_items = []
            for c_idx, cell in enumerate(self.cells[r_idx]):
                txt = cell.text if cell.text else ""
                if cell.is_uncertain and not cell.is_empty:
                    txt += " (?)"
                row_items.append(txt.ljust(col_widths[c_idx]))
            lines.append("| " + " | ".join(row_items) + " |")

        return "\n".join(lines)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for UI review or export."""
        return {
            "num_rows": self.num_rows,
            "num_cols": self.num_cols,
            "mode": self.mode,
            "data": self.data,
            "uncertain_count": len(self.uncertain_cells),
            "cells": [
                [
                    {
                        "row": c.row_idx,
                        "col": c.col_idx,
                        "text": c.text,
                        "confidence": c.confidence,
                        "is_empty": c.is_empty,
                        "is_uncertain": c.is_uncertain,
                        "bbox": {"x": c.bbox.x, "y": c.bbox.y, "w": c.bbox.w, "h": c.bbox.h},
                    }
                    for c in row
                ]
                for row in self.cells
            ],
        }


class TableReconstructionEngine:
    """
    Coordinates table layout detection and handwriting recognition to assemble
    a 2D structured table from document images.
    """

    def __init__(
        self,
        table_detector: Optional[TableDetector] = None,
        recognition_service: Optional["HandwritingRecognitionService"] = None,
        cell_inset_margin: int = 4,
    ) -> None:
        self.detector = table_detector or TableDetector()
        if recognition_service is None:
            from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
            recognition_service = HandwritingRecognitionService()
        self.recognition_service = recognition_service
        self.cell_inset_margin = cell_inset_margin

    def reconstruct_table(
        self,
        prep_result: PreprocessingResult,
        force_mode: Optional[str] = None,
    ) -> StructuredTable:
        """
        Reconstruct a structured 2D table from a preprocessed document image.

        Args:
            prep_result: PreprocessingResult containing binarized layout image and enhanced OCR image.
            force_mode: Optional 'ruled' or 'unruled' override.

        Returns:
            StructuredTable containing segmented, recognized, and confidence-scored cells.
        """
        logger.info("Detecting table layout (force_mode=%s)...", force_mode)

        # 1. Detect Layout (Cells, Rows, Columns)
        layout = self.detector.detect_layout(prep_result.binarized, force_mode=force_mode)
        logger.info(
            "Detected %s table with %d rows and %d columns (%d cells total)",
            layout.mode,
            layout.num_rows,
            layout.num_cols,
            len(layout.cells),
        )

        # 2. Extract crops and prepare 2D matrix
        source_image = prep_result.deskewed if prep_result.deskewed is not None else prep_result.enhanced

        # Initialize full 2D matrix
        matrix: List[List[CellInfo]] = [
            [
                CellInfo(
                    row_idx=r,
                    col_idx=c,
                    bbox=BoundingBox(0, 0, 0, 0),
                    is_empty=True,
                )
                for c in range(layout.num_cols)
            ]
            for r in range(layout.num_rows)
        ]

        # 3. Process each detected cell & prepare crops for batched recognition
        cell_crops_to_recognize = []
        non_empty_cells = []

        for cell in layout.cells:
            r, c = cell.row_idx, cell.col_idx
            if r >= layout.num_rows or c >= layout.num_cols:
                continue

            # Inset margin to avoid cropping outer grid border lines
            inset = self.cell_inset_margin if layout.mode == "ruled" else 0
            raw_cell_crop = cell.bbox.crop_from(source_image, margin=-inset)
            cell.original_crop = raw_cell_crop.copy()

            # Crop tight around actual ink strokes inside the cell with robust border suppression and padding
            from ink2excel.core.preprocessing import crop_cell_ink_robust
            if layout.mode == "ruled":
                cell_crop = crop_cell_ink_robust(raw_cell_crop, padding=14, min_height=56)
            else:
                cell_crop = crop_cell_ink(raw_cell_crop)

            if cell_crop.size == 0 or cell.is_empty:
                cell.is_empty = True
                cell.text = ""
                cell.confidence = 1.0
                cell.is_uncertain = False
                cell.original_text = ""
                cell.raw_text = ""
            else:
                cell_crops_to_recognize.append(cell_crop)
                non_empty_cells.append(cell)

            matrix[r][c] = cell

        # Batched recognition on non-empty crops (batch_size=4 optimal for CPU)
        if cell_crops_to_recognize:
            rec_results = None
            if hasattr(self.recognition_service, "recognize_crops_batch"):
                batch_res = self.recognition_service.recognize_crops_batch(
                    cell_crops_to_recognize,
                    batch_size=4,
                )
                if isinstance(batch_res, list) and batch_res and hasattr(batch_res[0], "text"):
                    rec_results = batch_res

            if rec_results is None:
                rec_results = [
                    self.recognition_service.recognize_crop(c)
                    for c in cell_crops_to_recognize
                ]

            for target_cell, rec_result in zip(non_empty_cells, rec_results):
                target_cell.text = rec_result.text
                target_cell.original_text = rec_result.text
                target_cell.confidence = rec_result.confidence
                target_cell.is_empty = rec_result.is_empty
                target_cell.is_uncertain = rec_result.is_uncertain
                target_cell.raw_text = rec_result.raw_text

        structured_table = StructuredTable(
            num_rows=layout.num_rows,
            num_cols=layout.num_cols,
            mode=layout.mode,
            cells=matrix,
            boundary=layout.boundary,
        )

        # 4. Contextual validation for mixed content (Dates, Amounts, Statuses, IDs)
        from ink2excel.core.mixed_content import ContextualTableValidator
        validation_report = ContextualTableValidator.validate_table(structured_table)
        logger.info(
            "Contextual validation: %s columns, %d cells flagged for review",
            validation_report.get("column_types"),
            validation_report.get("flagged_cells", 0),
        )

        # 5. Context-aware OCR correction engine
        from ink2excel.core.ocr_correction import ContextAwareCorrectionEngine
        correction_report = ContextAwareCorrectionEngine.correct_table(structured_table)
        logger.info(
            "Context-aware correction: %d auto-accepted, %d suggested for review",
            correction_report.get("auto_accepted_corrections", 0),
            correction_report.get("suggested_corrections", 0),
        )

        logger.info(
            "Table reconstruction complete. Uncertain cells: %d",
            len(structured_table.uncertain_cells),
        )
        return structured_table

    def reconstruct_document(
        self,
        prep_result: PreprocessingResult,
        force_mode: Optional[str] = None,
    ) -> Any:
        """
        Reconstruct a complete structured document with semantic understanding of
        title, subtitle, table headers, data rows, and footers.
        """
        from ink2excel.core.document_layout import SemanticDocumentEngine
        engine = SemanticDocumentEngine(
            recognition_service=self.recognition_service,
            cell_inset_margin=self.cell_inset_margin,
        )
        return engine.reconstruct_document(prep_result, force_mode=force_mode)
