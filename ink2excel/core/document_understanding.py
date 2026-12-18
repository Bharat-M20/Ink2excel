"""Intelligent Document Understanding Pipeline for Ink2Excel (Phase 8H).

Orchestrates the complete 16-stage document understanding system:
1. Image Quality Assessment (sharpness, blur, contrast, exposure)
2. Orientation Detection & Correction (0°, 90°, 180°, 270° + fine deskewing)
3. Image Preprocessing (bilateral filtering, CLAHE contrast enhancement)
4. Document Layout Detection (Header zone, Table region, Footer zone)
5. Title & Heading Detection (Title, Subtitle, Document Date)
6. Table Region Detection (Single or multiple table bounding boxes)
7. Column Header Recognition (Row 0 extracted and interpreted)
8. Row & Cell Segmentation (Coordinate mapping, ink bounding, original crop preservation)
9. Handwriting Recognition (Offline English handwriting recognition)
10. Context-Aware OCR Correction (Semantic dictionary, regex typo repair, suggestions)
11. Column Type Inference (Interprets standard & unfamiliar columns via hybrid analysis)
12. Table Reconstruction (Strict structural integrity without drift)
13. Data Validation (Calendar, numeric precision, leading zeros)
14. Confidence Scoring (OCR text, Header, Row, Column, Overall Table)
15. Editable Table Preview (UI review integration)
16. Excel Generation (Clean OpenPyXL export)
"""

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple, Callable, Union
import numpy as np

from ink2excel.core.image_quality import assess_image_quality, detect_orthogonal_orientation, correct_orientation_and_deskew, ImageQualityReport
from ink2excel.core.preprocessing import preprocess_image, PreprocessingResult, load_image_as_rgb
from ink2excel.core.table_detection import TableDetector, TableLayout, BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import TableReconstructionEngine, StructuredTable, crop_cell_ink
from ink2excel.core.document_layout import (
    DocumentLayoutAnalyzer,
    DocumentLayout,
    StructuredDocument,
    DocumentHeading,
    DocumentFooter,
    SemanticDocumentEngine,
)
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from ink2excel.core.mixed_content import ContextualTableValidator, ColumnSemanticType
from ink2excel.core.ocr_correction import ContextAwareCorrectionEngine
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from ink2excel.models.model_loader import ModelLoader
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()


@dataclass
class ColumnUnderstanding:
    """Interpreted column semantics, detected headers, and inferred data types."""
    col_idx: int
    header_name: str
    semantic_type: str            # "date", "amount", "quantity", "status", "identifier", "phone", "percentage", "text"
    type_confidence: float        # [0.0, 1.0]
    inferred_from: str            # "header_keyword", "value_patterns", "hybrid", "fallback"
    is_custom_header: bool        # True if header is unfamiliar / domain-specific
    sample_values: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "col_idx": self.col_idx,
            "header_name": self.header_name,
            "semantic_type": self.semantic_type,
            "type_confidence": round(self.type_confidence, 2),
            "inferred_from": self.inferred_from,
            "is_custom_header": self.is_custom_header,
            "sample_values": self.sample_values[:3],
        }


@dataclass
class MultiLevelConfidenceReport:
    """Comprehensive multi-level confidence scoring across document understanding stages."""
    ocr_confidence: float               # Mean token recognition confidence
    header_detection_confidence: float  # Confidence in column header identification
    row_detection_confidence: float     # Consistency of row horizontal baselines
    column_assignment_confidence: float # Proximity of cells to column centers
    overall_table_confidence: float     # Composite table reconstruction confidence
    uncertain_cells_count: int          # Number of cells requiring human verification
    requires_human_review: bool         # True if document contains low confidence elements

    def to_dict(self) -> dict:
        return {
            "ocr_confidence": round(self.ocr_confidence, 3),
            "header_detection_confidence": round(self.header_detection_confidence, 3),
            "row_detection_confidence": round(self.row_detection_confidence, 3),
            "column_assignment_confidence": round(self.column_assignment_confidence, 3),
            "overall_table_confidence": round(self.overall_table_confidence, 3),
            "uncertain_cells_count": self.uncertain_cells_count,
            "requires_human_review": self.requires_human_review,
        }


@dataclass
class DocumentUnderstandingResult:
    """End-to-end outcome of the Intelligent Document Understanding Pipeline."""
    quality_report: ImageQualityReport
    structured_doc: StructuredDocument
    column_understandings: List[ColumnUnderstanding]
    confidence_report: MultiLevelConfidenceReport
    relationships: Dict[str, str]
    stage_timings_ms: Dict[str, float]
    image_path: Optional[Path] = None

    @property
    def table(self) -> StructuredTable:
        return self.structured_doc.table or self.structured_doc

    @property
    def has_table(self) -> bool:
        """Return True if a reconstructed table exists and has rows."""
        t = self.table
        return t is not None and t.num_rows > 0

    @property
    def quality(self) -> ImageQualityReport:
        """Alias forwarding to quality_report."""
        return self.quality_report

    @property
    def heading(self) -> Optional[DocumentHeading]:
        """Alias forwarding to structured_doc.heading."""
        return getattr(self.structured_doc, "heading", None)


    @property
    def title(self) -> Optional[DocumentHeading]:
        return self.structured_doc.title

    @property
    def subtitle(self) -> Optional[DocumentHeading]:
        return self.structured_doc.subtitle

    @property
    def notes(self) -> List[DocumentFooter]:
        return self.structured_doc.notes

    @property
    def footer(self) -> Optional[DocumentFooter]:
        return self.structured_doc.footer

    @property
    def footers(self) -> List[DocumentFooter]:
        res = []
        if self.structured_doc.footer:
            res.append(self.structured_doc.footer)
        res.extend(self.structured_doc.notes)
        return res

    @property
    def metadata(self) -> dict:
        return {"timings": self.stage_timings_ms}

    @property
    def column_semantics(self) -> Dict[str, dict]:
        return {col.header_name: col.to_dict() for col in self.column_understandings}

    def to_dict(self) -> dict:
        return {
            "quality": self.quality_report.to_dict(),
            "confidence": self.confidence_report.to_dict(),
            "columns": [col.to_dict() for col in self.column_understandings],
            "relationships": self.relationships,
            "stage_timings_ms": self.stage_timings_ms,
            "document": self.structured_doc.to_dict(),
        }


class IntelligentDocumentPipeline:
    """
    Unified engine orchestrating all 16 stages of document understanding for handwritten tables.
    """

    def __init__(
        self,
        model_loader: Optional["ModelLoader"] = None,
        recognition_service: Optional[HandwritingRecognitionService] = None,
    ) -> None:
        self.loader = model_loader
        self.recognition_service = recognition_service or HandwritingRecognitionService(model_loader=self.loader)
        self.layout_analyzer = DocumentLayoutAnalyzer()
        self.table_detector = TableDetector()

    def process(
        self,
        image_source: Union[Path, str, np.ndarray],
        force_mode: Optional[str] = None,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> DocumentUnderstandingResult:
        """Backward-compatible alias for process_document."""
        return self.process_document(
            image_source=image_source,
            force_mode=force_mode,
            progress_callback=progress_callback,
        )

    def process_document(
        self,
        image_source: Union[Path, str, np.ndarray],
        force_mode: Optional[str] = None,
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> DocumentUnderstandingResult:
        """
        Execute the complete 16-stage Intelligent Document Understanding Pipeline.

        Args:
            image_source: Image file path or RGB numpy array.
            force_mode: Optional 'ruled' or 'unruled' override.
            progress_callback: Optional callback receiving (percent: int, message: str).

        Returns:
            DocumentUnderstandingResult with structured document, column understanding, and confidence.
        """
        timings: Dict[str, float] = {}
        img_path = Path(image_source) if isinstance(image_source, (str, Path)) else None

        def _notify(pct: int, msg: str):
            if progress_callback:
                progress_callback(pct, msg)

        # -------------------------------------------------------------
        # STAGE 1: Image Quality Assessment
        # -------------------------------------------------------------
        _notify(5, "Stage 1/16: Assessing image quality (sharpness, blur, contrast)...")
        t0 = time.perf_counter()
        rgb_raw = load_image_as_rgb(image_source)
        quality_rep = assess_image_quality(rgb_raw)
        timings["1_quality_assessment_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        logger.info(
            "Quality Assessment: %s (Quality Score: %.2f, Blur: %.1f, Contrast: %.1f)",
            quality_rep.overall_quality,
            quality_rep.quality_score,
            quality_rep.blur_score,
            quality_rep.contrast_score,
        )

        # -------------------------------------------------------------
        # STAGE 2: Orientation Detection & Correction
        # -------------------------------------------------------------
        _notify(10, "Stage 2/16: Checking document orientation and alignment...")
        t0 = time.perf_counter()
        ortho_deg = quality_rep.detected_orientation_deg
        if ortho_deg != 0:
            logger.info("Auto-rotating document by %d° to restore horizontal orientation", ortho_deg)
            rgb_oriented = correct_orientation_and_deskew(rgb_raw, fine_skew_deg=0.0, orthogonal_deg=ortho_deg)
        else:
            rgb_oriented = rgb_raw
        timings["2_orientation_correction_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # -------------------------------------------------------------
        # STAGE 3: Image Preprocessing (Denoising & CLAHE Contrast)
        # -------------------------------------------------------------
        _notify(18, "Stage 3/16: Preprocessing document and normalizing paper contrast...")
        t0 = time.perf_counter()
        prep_result: PreprocessingResult = preprocess_image(rgb_oriented)
        timings["3_preprocessing_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # -------------------------------------------------------------
        # STAGE 4, 5, 6: Document Layout, Headings & Table Region Detection
        # -------------------------------------------------------------
        _notify(28, "Stage 4-6/16: Analyzing document layout, headings, and table bounds...")
        t0 = time.perf_counter()
        layout: DocumentLayout = self.layout_analyzer.analyze_layout(
            prep_result.binarized,
            force_mode=force_mode,
        )
        timings["4_5_6_layout_detection_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # -------------------------------------------------------------
        # STAGE 7 & 8: Column Header, Row and Cell Segmentation
        # -------------------------------------------------------------
        _notify(40, "Stage 7-8/16: Segmenting table cells and extracting column headers...")
        t0 = time.perf_counter()
        source_img = prep_result.deskewed if prep_result.deskewed is not None else prep_result.enhanced
        table_layout = layout.table_layout
        if table_layout is None:
            table_layout = self.table_detector.detect_layout(prep_result.binarized, force_mode=force_mode)

        # Build 2D matrix
        num_rows = table_layout.num_rows
        num_cols = table_layout.num_cols
        matrix: List[List[CellInfo]] = [
            [
                CellInfo(row_idx=r, col_idx=c, bbox=BoundingBox(0, 0, 0, 0), is_empty=True)
                for c in range(num_cols)
            ]
            for r in range(num_rows)
        ]

        cell_crops_to_infer = []
        cells_to_infer = []

        from ink2excel.core.preprocessing import crop_cell_ink_robust
        from ink2excel.core.table_reconstruction import crop_cell_ink

        for cell in table_layout.cells:
            r, c = cell.row_idx, cell.col_idx
            if r >= num_rows or c >= num_cols:
                continue

            inset = 4 if table_layout.mode == "ruled" else 0
            raw_cell_crop = cell.bbox.crop_from(source_img, margin=-inset)
            cell.original_crop = raw_cell_crop.copy()

            if table_layout.mode == "ruled":
                cell_crop = crop_cell_ink_robust(raw_cell_crop, padding=14, min_height=56)
            else:
                cell_crop = crop_cell_ink(raw_cell_crop)

            if cell_crop.size == 0 or cell.is_empty:
                cell.is_empty = True
                cell.text = ""
                cell.confidence = 1.0
                cell.is_uncertain = False
            else:
                cell_crops_to_infer.append(cell_crop)
                cells_to_infer.append(cell)

            matrix[r][c] = cell

        timings["7_8_cell_segmentation_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # -------------------------------------------------------------
        # STAGE 9: Handwriting Recognition (Offline OCR)
        # -------------------------------------------------------------
        _notify(55, f"Stage 9/16: Reading {len(cell_crops_to_infer)} handwritten cells with local AI...")
        t0 = time.perf_counter()
        if cell_crops_to_infer:
            rec_results = self.recognition_service.recognize_crops_batch(
                cell_crops_to_infer,
                batch_size=8,
            )
            for target_cell, rec in zip(cells_to_infer, rec_results):
                target_cell.text = rec.text
                target_cell.original_text = rec.text
                target_cell.confidence = rec.confidence
                target_cell.is_empty = rec.is_empty
                target_cell.is_uncertain = rec.is_uncertain
                target_cell.raw_text = rec.raw_text

        timings["9_handwriting_recognition_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # -------------------------------------------------------------
        # Headings & Footers Recognition
        # -------------------------------------------------------------
        title: Optional[DocumentHeading] = None
        subtitle: Optional[DocumentHeading] = None
        notes: List[DocumentFooter] = []
        footer: Optional[DocumentFooter] = None

        if layout.title_box:
            title = self._recognize_heading(layout.title_box, source_img, default_level="title")
        if layout.subtitle_box:
            subtitle = self._recognize_heading(layout.subtitle_box, source_img, default_level="subtitle")
        if layout.footer_box:
            footer = self._recognize_footer(layout.footer_box, source_img, default_category="total")
        for n_box in layout.note_boxes:
            notes.append(self._recognize_footer(n_box, source_img, default_category="note"))

        # Build initial structured table
        structured_table = StructuredTable(
            num_rows=num_rows,
            num_cols=num_cols,
            mode=table_layout.mode,
            cells=matrix,
            boundary=table_layout.boundary,
        )

        # -------------------------------------------------------------
        # STAGE 10 & 11: Context-Aware OCR Correction & Column Understanding
        # -------------------------------------------------------------
        _notify(72, "Stage 10-11/16: Applying context-aware OCR corrections and column type inference...")
        t0 = time.perf_counter()
        # Interpret column headers and semantics
        column_understandings = self._understand_table_columns(structured_table)
        structured_table.column_understandings = column_understandings

        # Apply Context-Aware OCR Correction Engine
        if table_layout.mode != "notes":
            ContextAwareCorrectionEngine.correct_table(structured_table)
        timings["10_11_correction_and_semantics_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # -------------------------------------------------------------
        # STAGE 12 & 13: Table Reconstruction & Data Validation
        # -------------------------------------------------------------
        _notify(84, "Stage 12-13/16: Validating table structure, dates, amounts, and numeric integrity...")
        t0 = time.perf_counter()
        validation_report = ContextualTableValidator.validate_table(structured_table)
        timings["12_13_validation_reconstruction_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # -------------------------------------------------------------
        # STAGE 14: Multi-Level Confidence Scoring
        # -------------------------------------------------------------
        _notify(92, "Stage 14/16: Computing multi-level confidence scores (OCR, Row, Col, Table)...")
        t0 = time.perf_counter()
        conf_report = self._compute_multilevel_confidence(structured_table, layout)
        timings["14_confidence_scoring_ms"] = round((time.perf_counter() - t0) * 1000, 2)

        # Build Document-to-Table Relationships
        relationships = self._determine_document_relationships(title, subtitle, structured_table, notes, footer)

        # Assemble unified StructuredDocument
        doc = StructuredDocument(
            title=title,
            subtitle=subtitle,
            table=structured_table,
            notes=notes,
            footer=footer,
            num_rows=num_rows,
            num_cols=num_cols,
            mode=table_layout.mode,
            cells=matrix,
            boundary=table_layout.boundary,
        )

        _notify(100, "Done! Document understanding complete.")

        return DocumentUnderstandingResult(
            quality_report=quality_rep,
            structured_doc=doc,
            column_understandings=column_understandings,
            confidence_report=conf_report,
            relationships=relationships,
            stage_timings_ms=timings,
            image_path=img_path,
        )

    def _recognize_heading(
        self,
        box: BoundingBox,
        source_image: np.ndarray,
        default_level: str = "title",
    ) -> DocumentHeading:
        """Crop and recognize a document heading line."""
        raw_crop = box.crop_from(source_image, margin=4)
        tight = crop_cell_ink(raw_crop)
        from ink2excel.core.handwriting_recognition import is_crop_blank
        if tight.size == 0 or is_crop_blank(tight):
            return DocumentHeading(text="", level=default_level, bbox=box, confidence=0.0, is_uncertain=True)

        rec = self.recognition_service.recognize_crop(tight)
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
        """Crop and recognize a document footer or total."""
        raw_crop = box.crop_from(source_image, margin=4)
        tight = crop_cell_ink(raw_crop)
        from ink2excel.core.handwriting_recognition import is_crop_blank
        if tight.size == 0 or is_crop_blank(tight):
            return DocumentFooter(text="", category=default_category, bbox=box, confidence=0.0, is_uncertain=True)

        rec = self.recognition_service.recognize_crop(tight)
        text = rec.text.strip()
        lower = text.lower()

        from ink2excel.core.document_layout import TOTAL_KEYWORDS, NOTE_KEYWORDS
        if any(kw in lower for kw in TOTAL_KEYWORDS):
            cat = "total"
        elif any(kw in lower for kw in NOTE_KEYWORDS):
            cat = "note"
        else:
            cat = default_category

        return DocumentFooter(
            text=text,
            category=cat,
            bbox=box,
            confidence=rec.confidence,
            is_uncertain=rec.is_uncertain or rec.confidence < 0.60,
            raw_text=rec.raw_text,
        )

    def _understand_table_columns(self, table: StructuredTable) -> List[ColumnUnderstanding]:
        """
        Interprets column headers and semantic data types for standard and unfamiliar columns.
        Uses hybrid analysis of header linguistic tokens and data value distributions.
        """
        understandings: List[ColumnUnderstanding] = []
        if not table.cells or table.num_rows == 0 or table.num_cols == 0:
            return understandings

        headers = [c.text for c in table.cells[0]]

        for c_idx in range(table.num_cols):
            header_txt = headers[c_idx] if c_idx < len(headers) else f"Col {c_idx+1}"
            col_data = [
                table.cells[r_idx][c_idx].text
                for r_idx in range(1, table.num_rows)
                if c_idx < len(table.cells[r_idx]) and not table.cells[r_idx][c_idx].is_empty
            ]

            sem_type, type_conf, method, is_custom = self._infer_column_semantics(header_txt, col_data)
            understandings.append(
                ColumnUnderstanding(
                    col_idx=c_idx,
                    header_name=header_txt,
                    semantic_type=sem_type,
                    type_confidence=type_conf,
                    inferred_from=method,
                    is_custom_header=is_custom,
                    sample_values=col_data[:3],
                )
            )

        return understandings

    @staticmethod
    def _infer_column_semantics(
        header: str,
        data_values: List[str],
    ) -> Tuple[str, float, str, bool]:
        """
        Infer semantic type, confidence, detection method, and custom header status.
        """
        import re
        from ink2excel.core.mixed_content import (
            DATE_KEYWORDS,
            AMOUNT_KEYWORDS,
            QUANTITY_KEYWORDS,
            STATUS_KEYWORDS,
            ID_KEYWORDS,
            TEXT_KEYWORDS,
            CANONICAL_STATUS_MAP,
        )

        h_clean = " ".join(header.strip().lower().split())

        # Core primary headers that represent standard document table columns
        CANONICAL_PRIMARY_HEADERS = {
            "name", "date", "item", "product", "quantity", "qty",
            "amount", "price", "total", "status", "phone", "address",
            "description", "id",
        }
        first_word = h_clean.split()[0] if h_clean.split() else ""
        is_known = h_clean in CANONICAL_PRIMARY_HEADERS or first_word in CANONICAL_PRIMARY_HEADERS

        # Check standard canonical keyword dictionaries
        matched_type = None

        if any(kw == h_clean or kw in h_clean.split() for kw in DATE_KEYWORDS):
            matched_type = "date"
        elif any(kw == h_clean or kw in h_clean.split() for kw in AMOUNT_KEYWORDS):
            matched_type = "amount"
        elif any(kw == h_clean or kw in h_clean.split() for kw in QUANTITY_KEYWORDS):
            matched_type = "quantity"
        elif any(kw == h_clean or kw in h_clean.split() for kw in STATUS_KEYWORDS):
            matched_type = "status"
        elif any(kw == h_clean or kw in h_clean.split() for kw in ID_KEYWORDS):
            matched_type = "identifier"
        elif any(kw in h_clean for kw in ("phone", "mobile", "tel", "contact")):
            matched_type = "phone"
        elif any(kw in h_clean for kw in ("percent", "%", "rate %", "margin")):
            matched_type = "percentage"
        elif any(kw == h_clean or kw in h_clean.split() for kw in TEXT_KEYWORDS):
            matched_type = "text"

        if not data_values:
            if matched_type:
                return matched_type, 0.90, "header_keyword", not is_known
            return "text", 0.50, "fallback", True

        # Inspect data value distribution
        total_vals = len(data_values)

        date_count = sum(1 for v in data_values if re.fullmatch(r"\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}", v))
        amount_count = sum(
            1 for v in data_values
            if re.fullmatch(r"([$€£₹¥])?\s*-?(\d{1,3}(,\d{3})+|\d+)(\.\d{1,2})?", v) and ("." in v or any(c in v for c in "$€£₹¥"))
        )
        status_count = sum(1 for v in data_values if v.lower() in CANONICAL_STATUS_MAP)
        leading_zero_count = sum(1 for v in data_values if re.fullmatch(r"0\d+", v))
        phone_count = sum(
            1 for v in data_values
            if (re.search(r"[\-\.\s\(\)]", v) and len(re.sub(r"\D", "", v)) in (7, 10, 11))
            or (len(re.sub(r"\D", "", v)) in (10, 11) and not v.startswith("00"))
        )
        pct_count = sum(1 for v in data_values if "%" in v or re.fullmatch(r"\d+(\.\d+)?%", v))
        num_count = sum(1 for v in data_values if re.fullmatch(r"-?\d+(\.\d+)?", v))

        # Check hybrid consensus
        if matched_type:
            # Header matched; check if values support it
            if matched_type == "date" and date_count / total_vals >= 0.50:
                return "date", 0.98, "hybrid", not is_known
            if matched_type == "amount" and (amount_count / total_vals >= 0.50 or num_count / total_vals >= 0.50):
                return "amount", 0.96, "hybrid", not is_known
            if matched_type == "status" and status_count / total_vals >= 0.50:
                return "status", 0.95, "hybrid", not is_known
            return matched_type, 0.85, "header_keyword", not is_known

        # Unfamiliar or custom header: infer strictly from data patterns
        is_custom = True
        if date_count / total_vals >= 0.55:
            return "date", 0.92, "value_patterns", is_custom
        if amount_count / total_vals >= 0.55:
            return "amount", 0.90, "value_patterns", is_custom
        if pct_count / total_vals >= 0.55:
            return "percentage", 0.90, "value_patterns", is_custom
        if leading_zero_count / total_vals >= 0.40:
            return "identifier", 0.92, "value_patterns", is_custom
        if phone_count / total_vals >= 0.70:
            return "phone", 0.88, "value_patterns", is_custom
        if status_count / total_vals >= 0.60:
            return "status", 0.88, "value_patterns", is_custom
        if num_count / total_vals >= 0.70:
            if leading_zero_count > 0:
                return "identifier", 0.88, "value_patterns", is_custom
            return "quantity", 0.85, "value_patterns", is_custom

        return "text", 0.75, "value_patterns", is_custom

    @staticmethod
    def _compute_multilevel_confidence(
        table: StructuredTable,
        layout: DocumentLayout,
    ) -> MultiLevelConfidenceReport:
        """
        Calculate quantitative confidence scores across:
        - OCR text
        - Header detection
        - Row baseline detection
        - Column assignment
        - Overall table structure
        """
        non_empty_cells = []
        for row in table.cells:
            for c in row:
                if not c.is_empty and c.text.strip():
                    non_empty_cells.append(c)

        if not non_empty_cells:
            return MultiLevelConfidenceReport(
                ocr_confidence=1.0,
                header_detection_confidence=1.0,
                row_detection_confidence=1.0,
                column_assignment_confidence=1.0,
                overall_table_confidence=1.0,
                uncertain_cells_count=0,
                requires_human_review=False,
            )

        # 1. OCR text confidence
        ocr_conf = float(np.mean([c.confidence for c in non_empty_cells]))

        # 2. Header detection confidence
        # Evaluates whether Row 0 has distinct header semantics
        header_conf = 0.90
        if table.num_rows > 0:
            row0_texts = [c.text.lower() for c in table.cells[0] if not c.is_empty]
            from ink2excel.core.mixed_content import TEXT_KEYWORDS, ID_KEYWORDS, AMOUNT_KEYWORDS, QUANTITY_KEYWORDS, DATE_KEYWORDS
            all_kw = TEXT_KEYWORDS | ID_KEYWORDS | AMOUNT_KEYWORDS | QUANTITY_KEYWORDS | DATE_KEYWORDS
            kw_matches = sum(1 for t in row0_texts if any(kw in t for kw in all_kw))
            if row0_texts:
                header_conf = min(0.99, max(0.65, 0.70 + 0.30 * (kw_matches / len(row0_texts))))

        # 3. Row detection confidence (baseline alignment consistency)
        row_confidences = []
        for r_idx in range(table.num_rows):
            row_cells = [c for c in table.cells[r_idx] if not c.is_empty and c.bbox.w > 0]
            if len(row_cells) >= 2:
                y_centers = [c.bbox.center_y for c in row_cells]
                std_y = float(np.std(y_centers))
                # Perfect alignment: std < 4px -> 0.98. Slanted: std > 15px -> 0.60
                r_c = max(0.50, 1.0 - (std_y / 35.0))
                row_confidences.append(r_c)
            else:
                row_confidences.append(0.95)
        row_conf = float(np.mean(row_confidences)) if row_confidences else 0.95

        # 4. Column assignment confidence
        col_confidences = []
        for c_idx in range(table.num_cols):
            col_cells = [table.cells[r_idx][c_idx] for r_idx in range(table.num_rows) if not table.cells[r_idx][c_idx].is_empty and table.cells[r_idx][c_idx].bbox.w > 0]
            if len(col_cells) >= 2:
                x_centers = [c.bbox.center_x for c in col_cells]
                med_x = float(np.median(x_centers))
                avg_w = float(np.mean([c.bbox.w for c in col_cells]))
                # Dev from median column line
                devs = [abs(x - med_x) for x in x_centers]
                avg_dev = float(np.mean(devs))
                c_c = max(0.55, 1.0 - (avg_dev / max(20.0, avg_w)))
                col_confidences.append(c_c)
            else:
                col_confidences.append(0.95)
        col_conf = float(np.mean(col_confidences)) if col_confidences else 0.95

        # 5. Composite Table Confidence
        overall_table_conf = (
            0.45 * ocr_conf
            + 0.20 * col_conf
            + 0.20 * row_conf
            + 0.15 * header_conf
        )

        # Update each cell's multi-level confidence attributes
        uncertain_count = 0
        for r_idx in range(table.num_rows):
            for c_idx in range(table.num_cols):
                cell = table.cells[r_idx][c_idx]
                if cell.is_empty:
                    continue

                cell.ocr_confidence = round(cell.confidence, 3)
                cell.header_confidence = round(header_conf, 3)
                cell.row_confidence = round(row_confidences[r_idx] if r_idx < len(row_confidences) else 0.95, 3)
                cell.col_confidence = round(col_confidences[c_idx] if c_idx < len(col_confidences) else 0.95, 3)

                # Composite cell score
                comp_score = (
                    0.50 * cell.ocr_confidence
                    + 0.25 * cell.col_confidence
                    + 0.15 * cell.row_confidence
                    + 0.10 * (0.50 if cell.validation_warning else 1.0)
                )
                cell.overall_confidence = round(comp_score, 3)

                # Flag for human review
                if (
                    cell.is_uncertain
                    or cell.ocr_confidence < 0.70
                    or cell.overall_confidence < 0.72
                    or bool(cell.validation_warning)
                ):
                    cell.requires_human_review = True
                    cell.is_uncertain = True
                    uncertain_count += 1
                else:
                    cell.requires_human_review = False

        return MultiLevelConfidenceReport(
            ocr_confidence=ocr_conf,
            header_detection_confidence=header_conf,
            row_detection_confidence=row_conf,
            column_assignment_confidence=col_conf,
            overall_table_confidence=overall_table_conf,
            uncertain_cells_count=uncertain_count,
            requires_human_review=uncertain_count > 0,
        )

    @staticmethod
    def _determine_document_relationships(
        title: Optional[DocumentHeading],
        subtitle: Optional[DocumentHeading],
        table: StructuredTable,
        notes: List[DocumentFooter],
        footer: Optional[DocumentFooter],
    ) -> Dict[str, str]:
        """
        Determine semantic relationships between document heading and table.
        """
        rel = {
            "title_relationship": "none",
            "subtitle_relationship": "none",
            "notes_relationship": "none",
            "footer_relationship": "none",
        }

        if title and title.text.strip():
            rel["title_relationship"] = "primary_subject"  # Title defines scope of tabular dataset
            rel["title_description"] = f"Document title '{title.text}' provides the primary scope of the table records."

        if subtitle and subtitle.text.strip():
            # Check if subtitle is a date or reporting period
            from ink2excel.core.document_layout import DATE_REGEX
            temporal_patterns = re.compile(
                r"\b(q[1-4]|20\d\d|19\d\d|fy\s*\d+|annual|monthly|weekly|daily|"
                r"january|february|march|april|may|june|july|august|september|october|november|december|"
                r"jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b",
                re.IGNORECASE,
            )
            if DATE_REGEX.search(subtitle.text) or temporal_patterns.search(subtitle.text):
                rel["subtitle_relationship"] = "temporal_scope"
                rel["subtitle_description"] = f"Subtitle '{subtitle.text}' defines the temporal/reporting period of the table."
            else:
                rel["subtitle_relationship"] = "secondary_heading"
                rel["subtitle_description"] = f"Subtitle '{subtitle.text}' provides secondary classification."

        if footer and footer.text.strip():
            if footer.category == "total":
                rel["footer_relationship"] = "aggregation"
                rel["footer_description"] = "Bottom total summarizes column values."
            else:
                rel["footer_relationship"] = "footnote"

        if notes:
            rel["notes_relationship"] = "contextual_annotation"
            rel["notes_description"] = f"{len(notes)} note(s) provide footnotes and administrative annotations."

        return rel
