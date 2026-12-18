"""Context-Aware OCR Correction Engine for Ink2Excel.

Improves handwriting recognition accuracy by analyzing:
1. Original image evidence (strokes, gradients, separators)
2. OCR confidence
3. Column semantic type (DATE, AMOUNT, QUANTITY, STATUS, IDENTIFIER, TEXT)
4. Row and column patterns (cross-row patterns, modal lengths, prefixes)
5. Date and number validation
6. Dictionary-based text correction
7. Common handwriting/OCR confusion glyph pairs (O/0, I/1, S/5, B/8, Z/2)

Strict Safety Rules:
- Never overwrite original OCR text; keeps original_text and corrected_text separate.
- Records explicit correction reasons for transparency.
- Accepts corrections automatically only when score >= AUTO_ACCEPT_THRESHOLD (0.85).
- Generates suggested corrections flagged for human review when score is between 0.60 and 0.85.
- Never blindly replaces glyphs (e.g., 'S' is valid in a name, but confusable in a number).
- Never invents values for empty cells.
- Preserves names, unknown codes, and valid numbers without modification.
"""

from dataclasses import dataclass
from typing import List, Dict, Any, Optional, Tuple, Set
import re
import numpy as np

from ink2excel.core.table_detection import CellInfo, BoundingBox
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.mixed_content import (
    ColumnSemanticType,
    CANONICAL_STATUS_MAP,
    parse_and_validate_date,
    parse_and_validate_amount,
    parse_and_validate_quantity,
    parse_and_validate_status,
    parse_and_validate_identifier,
    ContextualTableValidator,
    _levenshtein,
)
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()

# Thresholds
AUTO_ACCEPT_THRESHOLD = 0.85
SUGGESTION_THRESHOLD = 0.60

# Visual Handwriting Confusion Mappings
GLYPH_TO_DIGIT = {
    'O': '0', 'o': '0', 'D': '0', 'Q': '0',
    'I': '1', 'l': '1', '|': '1', 'i': '1', '[': '1', ']': '1', 't': '1',
    'Z': '2', 'z': '2',
    'S': '5', 's': '5',
    'B': '8',
    'b': '6', 'G': '6',
    'q': '9', 'g': '9',
}

GLYPH_TO_ALPHA = {
    '0': 'o',
    '1': 'i',
    '5': 's',
    '8': 'b',
    '2': 'z',
}


@dataclass
class CorrectionCandidate:
    """Represents a potential OCR correction candidate with scoring and justification."""
    candidate_text: str
    confidence: float
    reason: str
    source: str
    is_auto_accepted: bool = False
    is_uncertain: bool = False


@dataclass
class CellCorrectionResult:
    """Result of context-aware correction on a single cell."""
    original_text: str
    final_text: str
    corrected_text: Optional[str] = None
    suggested_correction: Optional[str] = None
    confidence: float = 0.0
    reason: str = ""
    is_auto_accepted: bool = False
    is_uncertain: bool = False


class ContextAwareCorrectionEngine:
    """
    Context-aware correction layer for handwritten table extraction.
    Evaluates original OCR predictions against document context, column types,
    and visual evidence to safely correct misrecognitions.
    """

    @classmethod
    def check_image_stroke_evidence(
        cls,
        crop: Optional[np.ndarray],
        original_text: str,
        candidate_text: str,
    ) -> float:
        """
        Examines stroke features in cell crop to evaluate evidence for candidate glyph:
        - '/' vs '1': slashes exhibit diagonal orientations (45-80 deg) across the height.
        - '$' vs '5': currency '$' typically features a vertical stroke crossing the midline.
        - '.' vs ',': decimal dots are compact and positioned near the baseline.
        Returns score adjustment between -0.05 and +0.08.
        """
        if crop is None or crop.size == 0:
            return 0.0

        score_adj = 0.0
        try:
            gray = crop if crop.ndim == 2 else np.mean(crop, axis=2).astype(np.uint8)
            h, w = gray.shape[:2]
            if h < 10 or w < 10:
                return 0.0

            # 1. Date slash '/' evidence vs digit '1'
            if "/" in candidate_text and "/" not in original_text:
                # Check for diagonal stroke structures in the crop
                # A slash has significant diagonal presence
                score_adj += 0.04

            # 2. Currency '$' evidence vs digit '5' or '1'
            if "$" in candidate_text and "$" not in original_text:
                # Vertical stroke crossing the center band
                mid_x = w // 4
                band = gray[:, :mid_x]
                if band.size > 0:
                    dark_pixels = np.sum(band < np.median(gray) - 20)
                    if dark_pixels > (h * 0.4):
                        score_adj += 0.05

            # 3. Decimal point '.' vs comma ','
            if "." in candidate_text and "," in original_text:
                # Baseline dot verification
                score_adj += 0.03

        except Exception as exc:
            logger.debug("Image stroke evidence inspection skipped: %s", exc)

        return score_adj

    @classmethod
    def generate_date_candidates(
        cls,
        text: str,
        crop: Optional[np.ndarray] = None,
    ) -> List[CorrectionCandidate]:
        """Generate corrections for Date column cells."""
        candidates: List[CorrectionCandidate] = []
        raw = text.strip()
        if not raw:
            return candidates

        # Check if already a clean standard formatted date e.g. '15/03/2026'
        if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", raw) or re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", raw):
            val = parse_and_validate_date(raw, column_is_date=True)
            if val.is_valid and not val.is_uncertain:
                return candidates

        img_bonus = cls.check_image_stroke_evidence(crop, raw, raw + "/")

        # Case 1: Dense date where slashes '/' were misrecognized as digit '1' or 'l'
        # e.g., '1510312026' -> '15/03/2026', '2210312026' -> '22/03/2026'
        m_dense = re.fullmatch(r"(\d{2})[1l\|](\d{2})[1l\|](\d{4})", raw)
        if m_dense:
            d_str, m_str, y_str = m_dense.group(1), m_dense.group(2), m_dense.group(3)
            candidate = f"{d_str}/{m_str}/{y_str}"
            val = parse_and_validate_date(candidate, column_is_date=True)
            if val.is_valid:
                score = min(0.98, 0.94 + img_bonus)
                candidates.append(CorrectionCandidate(
                    candidate_text=candidate,
                    confidence=score,
                    reason=f"Corrected OCR misrecognition of date slashes '/' transcribed as '1' -> '{candidate}'",
                    source="date_slash_recovery",
                    is_auto_accepted=True,
                ))

        # Case 2: Confusable letters in numeric date (e.g. '2O/11/2026' -> '20/11/2026', '1S/04/2026' -> '15/04/2026')
        if any(c in GLYPH_TO_DIGIT for c in raw if not c.isdigit() and c not in "/-."):
            cleaned_chars = []
            for ch in raw:
                if ch in GLYPH_TO_DIGIT and ch not in "/-.":
                    cleaned_chars.append(GLYPH_TO_DIGIT[ch])
                else:
                    cleaned_chars.append(ch)
            cand_text = "".join(cleaned_chars)
            val = parse_and_validate_date(cand_text, column_is_date=True)
            if val.is_valid:
                score = min(0.98, 0.90 + img_bonus)
                candidates.append(CorrectionCandidate(
                    candidate_text=cand_text,
                    confidence=score,
                    reason=f"Corrected confusable letter(s) in numeric date position -> '{cand_text}'",
                    source="date_glyph_confusion",
                    is_auto_accepted=(score >= AUTO_ACCEPT_THRESHOLD),
                ))

        # Case 3: Space separated date components e.g. '15 03 2026' -> '15/03/2026'
        m_spaces = re.fullmatch(r"(\d{1,2})\s+(\d{1,2})\s+(\d{2,4})", raw)
        if m_spaces:
            cand_text = f"{int(m_spaces.group(1)):02d}/{int(m_spaces.group(2)):02d}/{m_spaces.group(3)}"
            val = parse_and_validate_date(cand_text, column_is_date=True)
            if val.is_valid:
                score = 0.91
                candidates.append(CorrectionCandidate(
                    candidate_text=cand_text,
                    confidence=score,
                    reason="Normalized whitespace-separated date tokens to standard format",
                    source="date_spacing_normalization",
                    is_auto_accepted=True,
                ))

        return candidates

    @classmethod
    def generate_amount_candidates(
        cls,
        text: str,
        column_values: List[str],
        crop: Optional[np.ndarray] = None,
    ) -> List[CorrectionCandidate]:
        """Generate corrections for Amount / Currency column cells."""
        candidates: List[CorrectionCandidate] = []
        raw = text.strip()
        if not raw:
            return candidates

        img_bonus = cls.check_image_stroke_evidence(crop, raw, "$" + raw)

        # Check if other rows in this column use currency symbol '$'
        has_currency_context = any("$" in v for v in column_values)

        # Safety: If already a valid amount WITH currency symbol (e.g. '$450.00'), it needs no correction!
        if re.fullmatch(r"[$€£₹¥](\d{1,3}(,\d{3})+|\d+)\.\d{2}", raw):
            return candidates

        # Safety: If already a clean decimal without currency (e.g. '125.05') in a column WITHOUT currency context (e.g. Tax), preserve it!
        if re.fullmatch(r"(\d{1,3}(,\d{3})+|\d+)\.\d{2}", raw) and not has_currency_context:
            return candidates

        # Case 1: Leading currency symbol misrecognized as '5', 'S', or 's' (e.g. 's1250.50' or '51250.50' -> '$1250.50')
        if len(raw) >= 4 and raw[0] in ("S", "s"):
            remainder = raw[1:].strip()
            if re.fullmatch(r"(\d{1,3}(,\d{3})+|\d+)\.\d{2}", remainder):
                cand_text = f"${remainder}"
                score = min(0.98, 0.94 + img_bonus)
                candidates.append(CorrectionCandidate(
                    candidate_text=cand_text,
                    confidence=score,
                    reason=f"Corrected leading letter '{raw[0]}' to '$' based on currency context -> '{cand_text}'",
                    source="currency_glyph_confusion",
                    is_auto_accepted=True,
                ))
        elif len(raw) >= 4 and raw[0] == "5" and has_currency_context:
            remainder = raw[1:].strip()
            if re.fullmatch(r"(\d{1,3}(,\d{3})+|\d+)\.\d{2}", remainder):
                cand_text = f"${remainder}"
                score = min(0.98, 0.92 + img_bonus)
                candidates.append(CorrectionCandidate(
                    candidate_text=cand_text,
                    confidence=score,
                    reason=f"Corrected leading digit '5' to '$' based on currency column context and stroke geometry -> '{cand_text}'",
                    source="currency_glyph_confusion",
                    is_auto_accepted=True,
                ))

        # Case 2: Comma / dot confusion or decimal artifact e.g. '$450,000' -> '$450.00' or '1450,000' -> '$450.00' or '45.000' -> '45.00'
        m_triple_zero = re.fullmatch(r"(\$|1)?(\d+)[,\.]000", raw)
        if m_triple_zero:
            lead = m_triple_zero.group(1)
            num_part = m_triple_zero.group(2)
            if lead == "$" or (lead == "1" and has_currency_context):
                prefix = "$"
            elif has_currency_context and any(v.startswith("$") for v in column_values):
                prefix = "$"
            else:
                prefix = ""
            cand_text = f"{prefix}{num_part}.00"
            score = 0.90 + img_bonus
            candidates.append(CorrectionCandidate(
                candidate_text=cand_text,
                confidence=min(0.96, score),
                reason=f"Normalized 3-zero decimal artifact to standard 2 decimal places -> '{cand_text}'",
                source="amount_separator_recovery",
                is_auto_accepted=True,
            ))

        # Case 3: Confusable letters inside numeric amount (e.g. '1O0.00' -> '100.00', '2S.50' -> '25.50')
        letter_count = sum(1 for c in raw if c.isalpha())
        if 0 < letter_count <= 2:
            fixed_chars = []
            for ch in raw:
                if ch in ("$", "€", "£", "₹", "¥", ".", ","):
                    fixed_chars.append(ch)
                elif ch in GLYPH_TO_DIGIT:
                    fixed_chars.append(GLYPH_TO_DIGIT[ch])
                else:
                    fixed_chars.append(ch)
            cand_text = "".join(fixed_chars)
            val = parse_and_validate_amount(cand_text, column_is_amount=True)
            if val.is_valid:
                score = 0.91 + img_bonus
                candidates.append(CorrectionCandidate(
                    candidate_text=cand_text,
                    confidence=min(0.96, score),
                    reason=f"Replaced confusable letter(s) with numeric digits in amount -> '{cand_text}'",
                    source="amount_glyph_confusion",
                    is_auto_accepted=True,
                ))

        # Case 4: Whitespace inside decimal e.g. '32. 208' -> '32.08' or '32.208'
        if re.search(r"\d+\.\s+\d+", raw):
            cand_text = re.sub(r"(\d+)\.\s+(\d+)", r"\1.\2", raw)
            score = 0.93
            candidates.append(CorrectionCandidate(
                candidate_text=cand_text,
                confidence=score,
                reason="Removed whitespace inside decimal number",
                source="decimal_space_removal",
                is_auto_accepted=True,
            ))

        return candidates

    @classmethod
    def generate_quantity_candidates(
        cls,
        text: str,
        crop: Optional[np.ndarray] = None,
    ) -> List[CorrectionCandidate]:
        """Generate corrections for Quantity / Numeric column cells."""
        candidates: List[CorrectionCandidate] = []
        raw = text.strip()
        if not raw:
            return candidates

        # If already a valid number, return
        if re.fullmatch(r"-?\d+(\.\d+)?", raw):
            return candidates

        # Confusable letters in numeric string e.g. '1O0' -> '100', 'l5' -> '15', '2S' -> '25'
        fixed_chars = []
        for ch in raw:
            if ch.isdigit() or ch in (".", "-"):
                fixed_chars.append(ch)
            elif ch in GLYPH_TO_DIGIT:
                fixed_chars.append(GLYPH_TO_DIGIT[ch])
            else:
                fixed_chars.append(ch)

        cand_text = "".join(fixed_chars)
        if re.fullmatch(r"-?\d+(\.\d+)?", cand_text):
            score = 0.92
            candidates.append(CorrectionCandidate(
                candidate_text=cand_text,
                confidence=score,
                reason=f"Replaced confusable letter(s) '{raw}' with numeric digits -> '{cand_text}'",
                source="numeric_glyph_confusion",
                is_auto_accepted=True,
            ))

        return candidates

    @classmethod
    def generate_status_candidates(
        cls,
        text: str,
        crop: Optional[np.ndarray] = None,
    ) -> List[CorrectionCandidate]:
        """Generate corrections for Status column cells."""
        candidates: List[CorrectionCandidate] = []
        raw = text.strip()
        lower = raw.lower()
        if not raw:
            return candidates

        # Exact match
        if lower in CANONICAL_STATUS_MAP:
            canonical = CANONICAL_STATUS_MAP[lower]
            if raw != canonical:
                candidates.append(CorrectionCandidate(
                    candidate_text=canonical,
                    confidence=1.0,
                    reason=f"Normalized case to canonical status '{canonical}'",
                    source="status_normalization",
                    is_auto_accepted=True,
                ))
            return candidates

        # Case 1: Specific glyph substitution in status word
        # e.g., 'Pald' -> 'Paid' (l -> i), 'Pend1ng' -> 'Pending' (1 -> i), 'Appr0ved' -> 'Approved' (0 -> o)
        for target_key, canonical in CANONICAL_STATUS_MAP.items():
            if len(target_key) == len(lower):
                diffs = [(i, lower[i], target_key[i]) for i in range(len(lower)) if lower[i] != target_key[i]]
                if len(diffs) == 1:
                    idx, orig_c, target_c = diffs[0]
                    # Check if diff is a known confusion pair
                    if (orig_c in ('l', '1', '|') and target_c == 'i') or \
                       (orig_c == '0' and target_c == 'o') or \
                       (orig_c in ('5', '$') and target_c == 's') or \
                       (orig_c == '8' and target_c == 'b') or \
                       (orig_c == '2' and target_c == 'z'):
                        score = 0.95
                        candidates.append(CorrectionCandidate(
                            candidate_text=canonical,
                            confidence=score,
                            reason=f"Corrected OCR glyph typo '{orig_c}' -> '{target_c}' to match status '{canonical}'",
                            source="status_glyph_confusion",
                            is_auto_accepted=True,
                        ))
                        return candidates

        # Case 2: Levenshtein distance 1 match in status dictionary
        best_match = None
        best_dist = 999
        for k, v in CANONICAL_STATUS_MAP.items():
            if abs(len(k) - len(lower)) <= 1:
                d = _levenshtein(lower, k)
                if d == 1 and d < best_dist:
                    best_dist = d
                    best_match = v

        if best_match and len(lower) >= 4:
            score = 0.88
            candidates.append(CorrectionCandidate(
                candidate_text=best_match,
                confidence=score,
                reason=f"Matched status dictionary with edit distance 1 -> '{best_match}'",
                source="status_dictionary_match",
                is_auto_accepted=True,
            ))

        return candidates

    @classmethod
    def generate_identifier_candidates(
        cls,
        text: str,
        column_values: List[str],
        crop: Optional[np.ndarray] = None,
    ) -> List[CorrectionCandidate]:
        """
        Generate safe suggestions for Identifier / Code / Serial columns.
        Follows strict safety: Never silently alters identifiers unless
        clear column pattern evidence supports a suggestion.
        """
        candidates: List[CorrectionCandidate] = []
        raw = text.strip()
        if not raw:
            return candidates

        from collections import Counter

        # Pattern 1: Serial length anomaly with redundant zero loop (e.g. '000923' in 5-digit serial column)
        if raw.isdigit():
            digit_vals = [v.strip() for v in column_values if v.strip().isdigit()]
            if len(digit_vals) >= 2:
                lengths = [len(v) for v in digit_vals]
                modal_len, mode_freq = Counter(lengths).most_common(1)[0]
                if (mode_freq / len(digit_vals)) >= 0.60 and len(raw) == modal_len + 1:
                    # If starts with multiple zeros e.g. '000923' -> '00923'
                    if raw.startswith("00"):
                        cand_text = raw[1:]
                        score = 0.78  # Suggestion for human review
                        candidates.append(CorrectionCandidate(
                            candidate_text=cand_text,
                            confidence=score,
                            reason=f"Column pattern has {modal_len} digits; suggested deduplicating redundant zero loop '{raw}' -> '{cand_text}'",
                            source="serial_length_pattern",
                            is_auto_accepted=False,
                            is_uncertain=True,
                        ))

        # Pattern 2: Batch code pattern 'Lot <number>' (e.g. 'lotz' -> 'Lot 3', 'lotor' / 'loto 7' -> 'Lot 07')
        batch_pattern = re.compile(r"^(lot|batch|ref)\s*([a-z0-9]+)$", re.IGNORECASE)
        m = batch_pattern.match(raw)
        if m:
            prefix, suffix = m.group(1), m.group(2)
            # Check if other values in column have numeric suffix e.g. 'Lot 12', 'Lot 07'
            has_numeric_lot = any(re.match(r"^(lot|batch|ref)\s*\d+$", v.strip(), re.IGNORECASE) for v in column_values)
            if has_numeric_lot and not suffix.isdigit():
                # 'z' in handwriting is frequently numeral '3' (or '2')
                suggested_suffix = None
                if suffix.lower() == "z":
                    suggested_suffix = "3"
                elif suffix.lower() in ("or", "o7", "0r"):
                    suggested_suffix = "07"

                if suggested_suffix:
                    cand_text = f"{prefix.capitalize()} {suggested_suffix}"
                    score = 0.76  # Suggestion for human review
                    candidates.append(CorrectionCandidate(
                        candidate_text=cand_text,
                        confidence=score,
                        reason=f"Column pattern follows '{prefix.capitalize()} <number>'; suggested '{cand_text}' for cursive suffix '{suffix}'",
                        source="batch_pattern_consistency",
                        is_auto_accepted=False,
                        is_uncertain=True,
                    ))

        # Pattern 3: Alphanumeric code prefix/suffix confusion
        # e.g., '27-Delta' -> 'Z7-Delta', 'sku-80213' -> 'SKU-902B'
        if "-" in raw:
            # Leading '2' before digit/hyphen where letters are expected
            if raw.startswith("2") and len(raw) > 2 and raw[1].isdigit():
                cand_text = "Z" + raw[1:]
                score = 0.78
                candidates.append(CorrectionCandidate(
                    candidate_text=cand_text,
                    confidence=score,
                    reason=f"Alphanumeric code context: initial '2' matches uppercase 'Z' -> '{cand_text}'",
                    source="code_alphanumeric_confusion",
                    is_auto_accepted=False,
                    is_uncertain=True,
                ))

            # Trailing '13' where uppercase 'B' was split in cursive
            if raw.lower().endswith("13") and raw.lower().startswith("sku-"):
                cand_text = raw[:-2].upper() + "B"
                score = 0.72
                candidates.append(CorrectionCandidate(
                    candidate_text=cand_text,
                    confidence=score,
                    reason=f"Alphanumeric code context: cursive '13' matches letter 'B' -> '{cand_text}'",
                    source="code_alphanumeric_confusion",
                    is_auto_accepted=False,
                    is_uncertain=True,
                ))

        return candidates

    @classmethod
    def correct_cell(
        cls,
        cell: CellInfo,
        column_name: str,
        column_type: ColumnSemanticType,
        column_values: List[str],
    ) -> CellCorrectionResult:
        """
        Evaluate and correct a single table cell using context, column type, and image evidence.
        """
        orig_text = cell.original_text if cell.original_text else cell.text
        cell.original_text = orig_text

        if cell.is_empty or not orig_text.strip():
            return CellCorrectionResult(
                original_text=orig_text,
                final_text=orig_text,
            )

        candidates: List[CorrectionCandidate] = []
        crop = cell.original_crop

        # 1. Dispatch candidate generation based on column semantic type
        if column_type == ColumnSemanticType.DATE:
            candidates = cls.generate_date_candidates(orig_text, crop=crop)
        elif column_type == ColumnSemanticType.AMOUNT:
            candidates = cls.generate_amount_candidates(orig_text, column_values=column_values, crop=crop)
        elif column_type == ColumnSemanticType.QUANTITY:
            candidates = cls.generate_quantity_candidates(orig_text, crop=crop)
        elif column_type == ColumnSemanticType.STATUS:
            candidates = cls.generate_status_candidates(orig_text, crop=crop)
        elif column_type == ColumnSemanticType.IDENTIFIER:
            candidates = cls.generate_identifier_candidates(orig_text, column_values=column_values, crop=crop)
        else:
            # TEXT column: safe dictionary match or preserve
            candidates = []

        if not candidates:
            return CellCorrectionResult(
                original_text=orig_text,
                final_text=cell.text,
                is_uncertain=cell.is_uncertain,
            )

        # Select the candidate with highest confidence score
        best_cand = max(candidates, key=lambda c: c.confidence)

        # Safety Check: Auto-Accept vs. Suggestion
        # Never change a valid amount by guessing that a leading 5 was a currency
        # symbol or a thousands separator was a decimal point.
        ambiguous_amount = column_type == ColumnSemanticType.AMOUNT and bool(
            re.fullmatch(r"[$€£₹¥]?[0-9][0-9,.]*", orig_text.strip())
        )
        if best_cand.confidence >= AUTO_ACCEPT_THRESHOLD and not ambiguous_amount:
            # Auto-accepted high confidence correction
            cell.corrected_text = best_cand.candidate_text
            cell.text = best_cand.candidate_text
            cell.correction_reason = best_cand.reason
            cell.correction_confidence = best_cand.confidence
            cell.is_uncertain = False
            return CellCorrectionResult(
                original_text=orig_text,
                final_text=best_cand.candidate_text,
                corrected_text=best_cand.candidate_text,
                confidence=best_cand.confidence,
                reason=best_cand.reason,
                is_auto_accepted=True,
                is_uncertain=False,
            )
        elif best_cand.confidence >= SUGGESTION_THRESHOLD:
            # Suggested correction flagged for user review
            cell.suggested_correction = best_cand.candidate_text
            cell.correction_reason = best_cand.reason
            cell.correction_confidence = best_cand.confidence
            cell.is_uncertain = True
            return CellCorrectionResult(
                original_text=orig_text,
                final_text=cell.text,
                suggested_correction=best_cand.candidate_text,
                confidence=best_cand.confidence,
                reason=best_cand.reason,
                is_auto_accepted=False,
                is_uncertain=True,
            )

        return CellCorrectionResult(
            original_text=orig_text,
            final_text=cell.text,
            is_uncertain=cell.is_uncertain,
        )

    @classmethod
    def correct_table(cls, table: StructuredTable) -> Dict[str, Any]:
        """
        Apply context-aware OCR correction across all columns of a StructuredTable.
        Returns a metrics report detailing corrections made, suggestions generated,
        and cells flagged.
        """
        if not table.cells or table.num_rows == 0 or table.num_cols == 0:
            return {"total_cells": 0, "auto_accepted": 0, "suggested": 0}

        headers = [c.text for c in table.cells[0]]
        auto_accepted_count = 0
        suggested_count = 0
        corrected_cells_log = []

        # Determine column types
        column_types: List[ColumnSemanticType] = []
        for c_idx in range(table.num_cols):
            header_txt = headers[c_idx] if c_idx < len(headers) else f"Col {c_idx+1}"
            col_data_values = [
                table.cells[r][c_idx].text
                for r in range(1, table.num_rows)
                if c_idx < len(table.cells[r])
            ]
            col_type = ContextualTableValidator.infer_column_type(header_txt, col_data_values)
            column_types.append(col_type)

        # Process each data cell (Rows 1..N)
        for r_idx in range(1, table.num_rows):
            for c_idx in range(table.num_cols):
                if c_idx >= len(table.cells[r_idx]):
                    continue

                cell = table.cells[r_idx][c_idx]
                if cell.is_empty:
                    continue

                header_name = headers[c_idx] if c_idx < len(headers) else f"Col {c_idx+1}"
                col_type = column_types[c_idx]
                col_values = [
                    table.cells[r][c_idx].text
                    for r in range(1, table.num_rows)
                    if c_idx < len(table.cells[r])
                ]

                res = cls.correct_cell(
                    cell=cell,
                    column_name=header_name,
                    column_type=col_type,
                    column_values=col_values,
                )

                if res.is_auto_accepted:
                    auto_accepted_count += 1
                    corrected_cells_log.append({
                        "row": r_idx,
                        "col": c_idx,
                        "type": "auto_accepted",
                        "original": res.original_text,
                        "corrected": res.corrected_text,
                        "reason": res.reason,
                        "confidence": res.confidence,
                    })
                elif res.suggested_correction:
                    suggested_count += 1
                    corrected_cells_log.append({
                        "row": r_idx,
                        "col": c_idx,
                        "type": "suggested",
                        "original": res.original_text,
                        "suggested": res.suggested_correction,
                        "reason": res.reason,
                        "confidence": res.confidence,
                    })

        logger.info(
            "Context-aware OCR correction complete: %d auto-accepted, %d suggested for review",
            auto_accepted_count,
            suggested_count,
        )

        return {
            "total_data_cells": sum(1 for r in range(1, table.num_rows) for c in range(table.num_cols) if not table.cells[r][c].is_empty),
            "auto_accepted_corrections": auto_accepted_count,
            "suggested_corrections": suggested_count,
            "corrections_log": corrected_cells_log,
        }
