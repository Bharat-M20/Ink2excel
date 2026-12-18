"""Document Heading and Header Intelligence for Ink2Excel.

Analyzes document layout to detect and distinguish:
- Document Title / Main Heading
- Secondary Heading / Subtitle / Date
- Table Column Headers
- Table Data Rows
- Notes, Footnotes, and Totals
- Uncertain Regions
"""

from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any, Union, TYPE_CHECKING
import re
import cv2
import numpy as np

from ink2excel.core.table_detection import BoundingBox, CellInfo, TableLayout, TableDetector
from ink2excel.core.table_reconstruction import StructuredTable, crop_cell_ink
from ink2excel.core.preprocessing import PreprocessingResult
from ink2excel.utils.logging_config import setup_logging

if TYPE_CHECKING:
    from ink2excel.core.handwriting_recognition import HandwritingRecognitionService

logger = setup_logging()

# Semantic keyword regexes
DATE_REGEX = re.compile(
    r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}|"
    r"(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4}|"
    r"date\s*[:\-]?\s*.+|\d{4}[/-]\d{1,2}[/-]\d{1,2})\b",
    re.IGNORECASE,
)

TITLE_KEYWORDS = {
    "report", "summary", "invoice", "statement", "sheet", "list", "records",
    "inventory", "sales", "expenses", "payroll", "budget", "log", "overview",
    "schedule", "roster", "attendance", "tracking", "order", "bill", "register",
    "ledger", "account", "status", "monthly", "weekly", "daily", "annual",
}

TOTAL_KEYWORDS = {
    "total", "grand total", "subtotal", "sum", "balance", "net total", "gross",
    "amount due", "final", "total:", "sum:",
}

NOTE_KEYWORDS = {
    "note", "notes", "footnote", "*", "remarks", "authorized", "signature",
    "signed", "prepared by", "verified", "nb", "n.b.", "notice",
}


@dataclass
class DocumentHeading:
    """Represents a document-level title, subtitle, or section heading."""
    text: str
    level: str  # "title", "subtitle", "date", "section"
    bbox: Optional[BoundingBox] = None
    confidence: float = 1.0
    is_uncertain: bool = False
    raw_text: str = ""


@dataclass
class DocumentFooter:
    """Represents a footnote, summary note, or bottom total."""
    text: str
    category: str  # "total", "note", "footnote"
    bbox: Optional[BoundingBox] = None
    confidence: float = 1.0
    is_uncertain: bool = False
    raw_text: str = ""


@dataclass
class StructuredDocument(StructuredTable):
    """
    Unified semantic document representation for Ink2Excel.
    
    Subclasses StructuredTable so it seamlessly behaves as a 2D table for
    any existing component, while adding document intelligence for titles,
    subtitles, headers, data rows, footers, and uncertainty tracking.
    """
    title: Optional[DocumentHeading] = None
    subtitle: Optional[DocumentHeading] = None
    table: Optional[StructuredTable] = None
    notes: List[DocumentFooter] = field(default_factory=list)
    footer: Optional[DocumentFooter] = None
    raw_blocks: List[Any] = field(default_factory=list)
    uncertain_regions: List[Any] = field(default_factory=list)

    def __init__(
        self,
        table: Optional[StructuredTable] = None,
        title: Optional[DocumentHeading] = None,
        subtitle: Optional[DocumentHeading] = None,
        notes: Optional[List[DocumentFooter]] = None,
        footer: Optional[DocumentFooter] = None,
        raw_blocks: Optional[List[Any]] = None,
        uncertain_regions: Optional[List[Any]] = None,
        num_rows: Optional[int] = None,
        num_cols: Optional[int] = None,
        mode: Optional[str] = None,
        cells: Optional[List[List[CellInfo]]] = None,
        boundary: Optional[BoundingBox] = None,
    ) -> None:
        self.table = table
        self.title = title
        self.subtitle = subtitle
        self.notes = notes or []
        self.footer = footer
        self.raw_blocks = raw_blocks or []
        self.uncertain_regions = uncertain_regions or []

        _rows = num_rows if num_rows is not None else (table.num_rows if table else 0)
        _cols = num_cols if num_cols is not None else (table.num_cols if table else 0)
        _mode = mode if mode is not None else (table.mode if table else "unknown")
        _cells = cells if cells is not None else (table.cells if table else [])
        _boundary = boundary if boundary is not None else (table.boundary if table else None)

        super().__init__(
            num_rows=_rows,
            num_cols=_cols,
            mode=_mode,
            cells=_cells,
            boundary=_boundary,
        )

    @property
    def has_heading(self) -> bool:
        return self.title is not None or self.subtitle is not None

    @property
    def table_headers(self) -> List[str]:
        """Return the column header labels (Row 0 of table)."""
        if self.num_rows > 0 and self.cells:
            return [c.text for c in self.cells[0]]
        return []

    @property
    def column_names(self) -> List[str]:
        """Alias for table_headers returning column names."""
        return self.table_headers

    @property
    def table_rows(self) -> List[List[str]]:
        """Return table data rows (Row 1..N of table)."""
        if self.num_rows > 1 and self.cells:
            return [[c.text for c in row] for row in self.cells[1:]]
        return []

    @property
    def all_uncertain(self) -> List[Any]:
        """Aggregate all uncertain headings, footers, and table cells."""
        uncertain = []
        if self.title and self.title.is_uncertain:
            uncertain.append(self.title)
        if self.subtitle and self.subtitle.is_uncertain:
            uncertain.append(self.subtitle)
        uncertain.extend(self.uncertain_cells)
        for n in self.notes:
            if n.is_uncertain:
                uncertain.append(n)
        if self.footer and self.footer.is_uncertain:
            uncertain.append(self.footer)
        return uncertain

    def to_dict(self) -> Dict[str, Any]:
        """Serialize structured document to dictionary."""
        return {
            "title": {
                "text": self.title.text,
                "level": self.title.level,
                "confidence": self.title.confidence,
                "is_uncertain": self.title.is_uncertain,
            } if self.title else None,
            "subtitle": {
                "text": self.subtitle.text,
                "level": self.subtitle.level,
                "confidence": self.subtitle.confidence,
                "is_uncertain": self.subtitle.is_uncertain,
            } if self.subtitle else None,
            "table_headers": self.table_headers,
            "table_rows": self.table_rows,
            "table": self.table.to_dict() if self.table else None,
            "notes": [
                {
                    "text": n.text,
                    "category": n.category,
                    "confidence": n.confidence,
                    "is_uncertain": n.is_uncertain,
                }
                for n in self.notes
            ],
            "footer": {
                "text": self.footer.text,
                "category": self.footer.category,
                "confidence": self.footer.confidence,
                "is_uncertain": self.footer.is_uncertain,
            } if self.footer else None,
            "all_uncertain_count": len(self.all_uncertain),
        }


@dataclass
class DocumentLayout:
    """Pre-OCR segmented layout regions."""
    mode: str  # "ruled" or "unruled"
    title_box: Optional[BoundingBox] = None
    subtitle_box: Optional[BoundingBox] = None
    table_layout: Optional[TableLayout] = None
    note_boxes: List[BoundingBox] = field(default_factory=list)
    footer_box: Optional[BoundingBox] = None
    uncertain_boxes: List[BoundingBox] = field(default_factory=list)


class DocumentLayoutAnalyzer:
    """
    Performs intelligent layout analysis on handwritten documents.
    
    Distinguishes titles, subtitles, dates, column headers, data rows,
    and bottom notes/totals based on position, size, spacing, alignment,
    border constraints, and column span.
    """

    def __init__(self, table_detector: Optional[TableDetector] = None) -> None:
        self.detector = table_detector or TableDetector()

    def analyze_layout(
        self,
        binarized: np.ndarray,
        force_mode: Optional[str] = None,
    ) -> DocumentLayout:
        """
        Segment binarized image into semantic regions (title, subtitle, table, notes).
        """
        # Ensure binary image has background=0, foreground=255
        if np.mean(binarized) > 127:
            inv_bin = cv2.bitwise_not(binarized)
        else:
            inv_bin = binarized.copy()

        has_lines, h_lines, v_lines = self.detector._extract_lines(inv_bin)

        if force_mode == "notes":
            # Keep each writing line together, even if the words are far apart.
            h, w = inv_bin.shape
            count = np.count_nonzero(inv_bin, axis=1)
            rows = np.flatnonzero((count >= max(2, w // 500)) & (count < .65 * w))
            cells = []
            for group in np.split(rows, np.flatnonzero(np.diff(rows) > max(4, h // 140)) + 1):
                if len(group) < 4:
                    continue
                top = max(0, int(group[0])-2)
                bottom = min(h, int(group[-1])+3)
                cells.append(CellInfo(len(cells), 0, BoundingBox(0, top, w, bottom-top)))
            if not cells:
                raise ValueError("No handwriting lines found. Try a clearer photo.")
            return DocumentLayout(mode="notes", table_layout=TableLayout("notes", len(cells), 1, cells))

        mode = force_mode
        if mode is None:
            mode = "ruled" if has_lines else "unruled"

        if mode == "ruled":
            layout = self._analyze_ruled_layout(inv_bin, h_lines, v_lines)
            if layout.table_layout is not None and layout.table_layout.num_rows > 0:
                return layout
            mode = "unruled"

        return self._analyze_unruled_layout(inv_bin)

    def _analyze_ruled_layout(
        self,
        inv_bin: np.ndarray,
        h_lines: np.ndarray,
        v_lines: np.ndarray,
    ) -> DocumentLayout:
        """Analyze layout for ruled document with grid lines."""
        h_img, w_img = inv_bin.shape[:2]

        # Detect table layout first
        table_layout = self.detector._detect_ruled_table(inv_bin, h_lines, v_lines)
        if table_layout is None or table_layout.boundary is None:
            # Fall back to line builder
            return DocumentLayout(mode="ruled", table_layout=table_layout)

        tb = table_layout.boundary

        title_box: Optional[BoundingBox] = None
        subtitle_box: Optional[BoundingBox] = None
        note_boxes: List[BoundingBox] = []
        footer_box: Optional[BoundingBox] = None

        # 1. Top region (above table boundary): look for titles/subtitles/dates
        if tb.y > 25:
            top_mask = inv_bin[0:max(0, tb.y - 6), :]
            top_boxes = self._extract_text_lines(top_mask, y_offset=0, max_w=w_img)

            if len(top_boxes) == 1:
                title_box = top_boxes[0]
            elif len(top_boxes) >= 2:
                title_box = top_boxes[0]
                subtitle_box = top_boxes[1]
                # Any extra lines above table can be secondary headings or notes
                if len(top_boxes) > 2:
                    note_boxes.extend(top_boxes[2:])

        # 2. Bottom region (below table boundary): look for notes, totals, footnotes
        if tb.y2 < (h_img - 25):
            bot_mask = inv_bin[min(h_img, tb.y2 + 6):h_img, :]
            bot_boxes = self._extract_text_lines(bot_mask, y_offset=tb.y2 + 6, max_w=w_img)

            if len(bot_boxes) == 1:
                # Could be a total or a note
                footer_box = bot_boxes[0]
            elif len(bot_boxes) > 1:
                footer_box = bot_boxes[0]
                note_boxes.extend(bot_boxes[1:])

        return DocumentLayout(
            mode="ruled",
            title_box=title_box,
            subtitle_box=subtitle_box,
            table_layout=table_layout,
            note_boxes=note_boxes,
            footer_box=footer_box,
        )

    def _analyze_unruled_layout(self, inv_bin: np.ndarray) -> DocumentLayout:
        """
        Analyze layout for unruled document relying on whitespace alignment,
        column span, and relative text sizes.
        """
        h_img, w_img = inv_bin.shape[:2]

        # 1. Extract all text blobs
        kernel_word = cv2.getStructuringElement(cv2.MORPH_RECT, (14, 3))
        text_blobs = cv2.dilate(inv_bin, kernel_word, iterations=1)
        contours, _ = cv2.findContours(text_blobs, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        text_boxes: List[BoundingBox] = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if w >= 10 and h >= 8 and w < w_img * 0.98 and h < h_img * 0.4:
                text_boxes.append(BoundingBox(x, y, w, h))

        if not text_boxes:
            # Fallback for empty image
            boundary = BoundingBox(0, 0, w_img, h_img)
            empty_layout = TableLayout(
                mode="unruled",
                num_rows=1,
                num_cols=1,
                cells=[CellInfo(row_idx=0, col_idx=0, bbox=boundary)],
                boundary=boundary,
            )
            return DocumentLayout(mode="unruled", table_layout=empty_layout)

        # 2. Group into lines by vertical overlap
        text_boxes.sort(key=lambda b: (b.y, b.x))
        lines: List[List[BoundingBox]] = []
        for box in text_boxes:
            placed = False
            for line in lines:
                if any(box.overlaps_vertically(item, min_overlap_ratio=0.35) for item in line):
                    line.append(box)
                    placed = True
                    break
            if not placed:
                lines.append([box])

        for line in lines:
            line.sort(key=lambda b: b.x)
        lines.sort(key=lambda l: sum(b.center_y for b in l) / len(l))

        # 3. Analyze line metrics
        line_metrics = []
        for line in lines:
            min_x = min(b.x for b in line)
            max_x2 = max(b.x2 for b in line)
            span_w = max_x2 - min_x
            avg_h = sum(b.h for b in line) / len(line)
            center_x = (min_x + max_x2) / 2.0
            avg_y = sum(b.center_y for b in line) / len(line)
            line_metrics.append({
                "line": line,
                "count": len(line),
                "span_w": span_w,
                "avg_h": avg_h,
                "center_x": center_x,
                "avg_y": avg_y,
                "min_x": min_x,
                "max_x2": max_x2,
            })

        # Calculate inter-row spacing among consecutive lines
        row_gaps = []
        for i in range(len(line_metrics) - 1):
            gap = line_metrics[i + 1]["avg_y"] - line_metrics[i]["avg_y"]
            row_gaps.append(gap)
        median_gap = float(np.median(row_gaps)) if row_gaps else 40.0

        # Find the multi-column core lines (lines with >= 2 items)
        multi_col_indices = [i for i, m in enumerate(line_metrics) if m["count"] >= 2]

        title_box: Optional[BoundingBox] = None
        subtitle_box: Optional[BoundingBox] = None
        footer_box: Optional[BoundingBox] = None
        note_boxes: List[BoundingBox] = []
        table_line_start = 0
        table_line_end = len(lines)

        if multi_col_indices:
            first_multi = multi_col_indices[0]
            last_multi = multi_col_indices[-1]

            # Check lines before the first multi-column row
            if first_multi > 0:
                # We have 1 or more lines above the multi-column table!
                candidate_top_lines = line_metrics[:first_multi]
                table_line_start = first_multi

                # Bounding box for line 0
                l0 = candidate_top_lines[0]
                box0 = BoundingBox(l0["min_x"], min(b.y for b in l0["line"]), l0["span_w"], int(max(b.y2 for b in l0["line"]) - min(b.y for b in l0["line"])))

                # Check if line 0 is a genuine heading (e.g. wide span, isolated, or larger font)
                table_span = max(m["span_w"] for m in line_metrics[first_multi:last_multi + 1])
                is_wide_or_tall = (l0["span_w"] > 0.35 * table_span) or (l0["avg_h"] >= 1.1 * line_metrics[first_multi]["avg_h"])
                has_gap = (first_multi < len(line_metrics) and (line_metrics[first_multi]["avg_y"] - l0["avg_y"]) >= 1.2 * median_gap)

                if is_wide_or_tall or has_gap or len(candidate_top_lines) >= 1:
                    title_box = box0

                    # If there's a second line above table
                    if len(candidate_top_lines) >= 2:
                        l1 = candidate_top_lines[1]
                        subtitle_box = BoundingBox(
                            l1["min_x"],
                            min(b.y for b in l1["line"]),
                            l1["span_w"],
                            int(max(b.y2 for b in l1["line"]) - min(b.y for b in l1["line"])),
                        )
                    if len(candidate_top_lines) > 2:
                        for l_extra in candidate_top_lines[2:]:
                            note_boxes.append(BoundingBox(
                                l_extra["min_x"],
                                min(b.y for b in l_extra["line"]),
                                l_extra["span_w"],
                                int(max(b.y2 for b in l_extra["line"]) - min(b.y for b in l_extra["line"])),
                            ))
            else:
                # First line itself has multiple columns:
                # e.g. "Name | Role | Dept | Ext"
                # It belongs to the table! No title detected.
                table_line_start = 0

            # Check lines after the last multi-column row
            if last_multi < (len(line_metrics) - 1):
                candidate_bot_lines = line_metrics[last_multi + 1:]
                table_line_end = last_multi + 1

                l_bot0 = candidate_bot_lines[0]
                footer_box = BoundingBox(
                    l_bot0["min_x"],
                    min(b.y for b in l_bot0["line"]),
                    l_bot0["span_w"],
                    int(max(b.y2 for b in l_bot0["line"]) - min(b.y for b in l_bot0["line"])),
                )
                if len(candidate_bot_lines) > 1:
                    for l_bot_extra in candidate_bot_lines[1:]:
                        note_boxes.append(BoundingBox(
                            l_bot_extra["min_x"],
                            min(b.y for b in l_bot_extra["line"]),
                            l_bot_extra["span_w"],
                            int(max(b.y2 for b in l_bot_extra["line"]) - min(b.y for b in l_bot_extra["line"])),
                        ))
        else:
            # No multi-column line (e.g. single-column list)
            # If line 0 is significantly taller or isolated, make it title
            if len(line_metrics) >= 2:
                l0 = line_metrics[0]
                l1 = line_metrics[1]
                if (l1["avg_y"] - l0["avg_y"]) >= 1.3 * median_gap or l0["avg_h"] > 1.25 * l1["avg_h"]:
                    title_box = BoundingBox(
                        l0["min_x"], min(b.y for b in l0["line"]), l0["span_w"], int(max(b.y2 for b in l0["line"]) - min(b.y for b in l0["line"]))
                    )
                    table_line_start = 1

        # 4. Construct table layout from table lines only using UnruledTableReconstructor!
        table_lines = lines[table_line_start:table_line_end]
        if not table_lines:
            table_lines = lines  # Fallback to avoid empty table

        table_boxes = [b for line in table_lines for b in line]
        from ink2excel.core.unruled_reconstruction import UnruledTableReconstructor
        reconstructor = UnruledTableReconstructor(
            min_token_width=max(6, self.detector.min_cell_width // 4),
            min_token_height=max(6, self.detector.min_cell_height // 3),
        )
        table_layout = reconstructor.reconstruct_from_boxes(table_boxes, inv_bin.shape[:2])

        return DocumentLayout(
            mode="unruled",
            title_box=title_box,
            subtitle_box=subtitle_box,
            table_layout=table_layout,
            note_boxes=note_boxes,
            footer_box=footer_box,
        )

    def _extract_text_lines(
        self,
        region_inv_bin: np.ndarray,
        y_offset: int,
        max_w: int,
    ) -> List[BoundingBox]:
        """Extract horizontally merged text line bounding boxes from an isolated region."""
        if region_inv_bin.size == 0 or np.sum(region_inv_bin > 0) < 50:
            return []

        kernel_line = cv2.getStructuringElement(cv2.MORPH_RECT, (25, 4))
        dilated = cv2.morphologyEx(region_inv_bin, cv2.MORPH_DILATE, kernel_line)
        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        boxes: List[BoundingBox] = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if w >= 25 and h >= 8 and w < max_w * 0.98:
                boxes.append(BoundingBox(x, y + y_offset, w, h))

        # Sort top to bottom by Y
        boxes.sort(key=lambda b: b.y)
        return boxes


class SemanticDocumentEngine:
    """
    Orchestrates document layout analysis and offline handwriting recognition
    to assemble a complete StructuredDocument.
    """

    def __init__(
        self,
        layout_analyzer: Optional[DocumentLayoutAnalyzer] = None,
        recognition_service: Optional["HandwritingRecognitionService"] = None,
        cell_inset_margin: int = 4,
    ) -> None:
        self.analyzer = layout_analyzer or DocumentLayoutAnalyzer()
        if recognition_service is None:
            from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
            recognition_service = HandwritingRecognitionService()
        self.recognition_service = recognition_service
        self.cell_inset_margin = cell_inset_margin

    def reconstruct_document(
        self,
        prep_result: PreprocessingResult,
        force_mode: Optional[str] = None,
    ) -> StructuredDocument:
        """
        Convert preprocessed image into a full StructuredDocument with semantic
        understanding of titles, subtitles, table headers, data, and notes.
        """
        logger.info("Executing semantic document layout analysis...")
        layout = self.analyzer.analyze_layout(prep_result.binarized, force_mode=force_mode)

        source_image = prep_result.deskewed if prep_result.deskewed is not None else prep_result.enhanced

        # 1. Recognize Title if present
        title: Optional[DocumentHeading] = None
        if layout.title_box:
            title = self._recognize_heading(
                layout.title_box,
                source_image,
                default_level="title",
            )
            logger.info("Detected Document Title: '%s' (uncertain=%s)", title.text, title.is_uncertain)

        # 2. Recognize Subtitle if present
        subtitle: Optional[DocumentHeading] = None
        if layout.subtitle_box:
            subtitle = self._recognize_heading(
                layout.subtitle_box,
                source_image,
                default_level="subtitle",
            )
            # Check if subtitle matches date pattern
            if DATE_REGEX.search(subtitle.text):
                subtitle.level = "date"
            logger.info("Detected Subtitle/Date: '%s' (level=%s)", subtitle.text, subtitle.level)

        # If title alone matches date pattern and no subtitle, reclassify level to date
        if title and not subtitle and DATE_REGEX.search(title.text):
            title.level = "date"

        # 3. Recognize Table Cells
        table_layout = layout.table_layout
        if table_layout and table_layout.num_rows > 0 and table_layout.num_cols > 0:
            matrix: List[List[CellInfo]] = [
                [
                    CellInfo(
                        row_idx=r,
                        col_idx=c,
                        bbox=BoundingBox(0, 0, 0, 0),
                        is_empty=True,
                    )
                    for c in range(table_layout.num_cols)
                ]
                for r in range(table_layout.num_rows)
            ]

            cell_crops_to_recognize = []
            non_empty_cells = []

            for cell in table_layout.cells:
                r, c = cell.row_idx, cell.col_idx
                if r >= table_layout.num_rows or c >= table_layout.num_cols:
                    continue

                inset = self.cell_inset_margin if table_layout.mode == "ruled" else 0
                raw_cell_crop = cell.bbox.crop_from(source_image, margin=-inset)
                cell.original_crop = raw_cell_crop.copy()

                from ink2excel.core.preprocessing import crop_cell_ink_robust
                if table_layout.mode == "ruled":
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

            # Check if bottom row of table is actually a Total row
            footer: Optional[DocumentFooter] = None
            if table_layout.num_rows >= 2:
                bottom_row = matrix[-1]
                first_text = bottom_row[0].text.lower().strip()
                if any(kw in first_text for kw in TOTAL_KEYWORDS):
                    # Identified bottom row as total
                    full_text = " ".join(c.text for c in bottom_row if c.text)
                    footer = DocumentFooter(
                        text=full_text,
                        category="total",
                        bbox=None,
                        confidence=min((c.confidence for c in bottom_row if not c.is_empty), default=1.0),
                        is_uncertain=any(c.is_uncertain for c in bottom_row),
                    )

            structured_table = StructuredTable(
                num_rows=table_layout.num_rows,
                num_cols=table_layout.num_cols,
                mode=table_layout.mode,
                cells=matrix,
                boundary=table_layout.boundary,
            )
            # Contextual validation for mixed content
            from ink2excel.core.mixed_content import ContextualTableValidator
            ContextualTableValidator.validate_table(structured_table)

            # Context-aware OCR correction engine
            from ink2excel.core.ocr_correction import ContextAwareCorrectionEngine
            ContextAwareCorrectionEngine.correct_table(structured_table)
        else:
            structured_table = StructuredTable(num_rows=0, num_cols=0, mode=layout.mode, cells=[])

        # 4. Recognize Footers (Totals / Notes outside table)
        if layout.footer_box and footer is None:
            footer = self._recognize_footer(layout.footer_box, source_image)

        notes: List[DocumentFooter] = []
        for n_box in layout.note_boxes:
            n_footer = self._recognize_footer(n_box, source_image, default_category="note")
            notes.append(n_footer)

        doc = StructuredDocument(
            title=title,
            subtitle=subtitle,
            table=structured_table,
            notes=notes,
            footer=footer,
        )

        logger.info(
            "Semantic document assembly complete: Title='%s', Subtitle='%s', Table=%d×%d, Footers=%d, Uncertain=%d",
            title.text if title else "[None]",
            subtitle.text if subtitle else "[None]",
            structured_table.num_rows,
            structured_table.num_cols,
            len(notes) + (1 if footer else 0),
            len(doc.all_uncertain),
        )
        return doc

    def _recognize_heading(
        self,
        box: BoundingBox,
        source_image: np.ndarray,
        default_level: str = "title",
    ) -> DocumentHeading:
        """Crop and recognize document heading with uncertainty checking."""
        raw_crop = box.crop_from(source_image, margin=4)
        tight_crop = crop_cell_ink(raw_crop)
        if tight_crop.size == 0:
            return DocumentHeading(
                text="",
                level=default_level,
                bbox=box,
                confidence=0.0,
                is_uncertain=True,
            )

        rec = self.recognition_service.recognize_crop(tight_crop)
        # Mark uncertain if low confidence or very short/empty
        is_uncertain = rec.is_uncertain or rec.confidence < 0.60 or len(rec.text.strip()) == 0

        return DocumentHeading(
            text=rec.text.strip(),
            level=default_level,
            bbox=box,
            confidence=rec.confidence,
            is_uncertain=is_uncertain,
            raw_text=rec.raw_text,
        )

    def _recognize_footer(
        self,
        box: BoundingBox,
        source_image: np.ndarray,
        default_category: str = "note",
    ) -> DocumentFooter:
        """Crop and recognize document footer/note with category detection."""
        raw_crop = box.crop_from(source_image, margin=4)
        tight_crop = crop_cell_ink(raw_crop)
        if tight_crop.size == 0:
            return DocumentFooter(
                text="",
                category=default_category,
                bbox=box,
                confidence=0.0,
                is_uncertain=True,
            )

        rec = self.recognition_service.recognize_crop(tight_crop)
        text = rec.text.strip()
        lower = text.lower()

        # Categorize
        if any(kw in lower for kw in TOTAL_KEYWORDS):
            category = "total"
        elif any(kw in lower for kw in NOTE_KEYWORDS):
            category = "note"
        else:
            category = default_category

        return DocumentFooter(
            text=text,
            category=category,
            bbox=box,
            confidence=rec.confidence,
            is_uncertain=rec.is_uncertain or rec.confidence < 0.60,
            raw_text=rec.raw_text,
        )
