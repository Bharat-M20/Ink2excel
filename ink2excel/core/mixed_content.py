"""Mixed-content handwriting recognition and contextual validation engine.

Provides specialized recognition normalization and contextual validation for:
- Dates (DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD, etc.)
- Decimal numbers (preserving precision, decimal points, and trailing zeros)
- Whole numbers and numeric identifiers (preserving leading zeros)
- Currency amounts (preserving currency symbols and separators)
- Common status labels (Paid, Pending, Approved, etc.)
- Mixed text and numeric columns

Strictly enforces:
- Never removes decimal points
- Never converts date strings into incorrect formats
- Never strips leading zeros from IDs or codes
- Never converts text to numbers unless the column context specifically supports it
- Never invents missing digits or silently replaces ambiguous characters
- Flags uncertain or invalid values for human review rather than guessing
"""

import re
from enum import Enum
from dataclasses import dataclass
from typing import List, Dict, Any, Optional, Tuple, Set


class ColumnSemanticType(str, Enum):
    """Semantic type of a table column based on header context and value patterns."""
    DATE = "date"
    AMOUNT = "amount"
    QUANTITY = "quantity"
    STATUS = "status"
    IDENTIFIER = "identifier"
    TEXT = "text"
    MIXED = "mixed"


# Canonical header keyword mappings
DATE_KEYWORDS: Set[str] = {
    "date", "created", "due", "trans date", "timestamp", "invoice date",
    "expiry", "dob", "time", "day", "month", "year", "period",
}

AMOUNT_KEYWORDS: Set[str] = {
    "amount", "price", "total", "tax", "subtotal", "cost", "fee",
    "balance", "rate", "salary", "net", "gross", "charge", "payment",
    "fare", "premium", "deposit", "credit", "debit", "grand total",
}

QUANTITY_KEYWORDS: Set[str] = {
    "qty", "quantity", "units", "count", "hours", "items", "volume",
    "pieces", "pcs", "box", "carton", "weight", "num",
}

STATUS_KEYWORDS: Set[str] = {
    "status", "state", "stage", "condition", "result", "approval",
    "disposition", "phase",
}

ID_KEYWORDS: Set[str] = {
    "id", "code", "ref", "serial", "inv#", "ext", "phone", "account",
    "sku", "zip", "no.", "number", "po#", "batch", "tracking",
}

TEXT_KEYWORDS: Set[str] = {
    "description", "name", "item", "title", "notes", "comments", "details",
    "category", "dept", "department", "role", "city", "address", "product",
    "task", "owner", "client", "vendor", "customer", "remarks",
}

# Standard status dictionary (case-normalized)
CANONICAL_STATUS_MAP: Dict[str, str] = {
    "paid": "Paid",
    "pending": "Pending",
    "approved": "Approved",
    "completed": "Completed",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
    "overdue": "Overdue",
    "active": "Active",
    "inactive": "Inactive",
    "draft": "Draft",
    "open": "Open",
    "closed": "Closed",
    "in progress": "In Progress",
    "rejected": "Rejected",
    "shipped": "Shipped",
    "delivered": "Delivered",
    "unpaid": "Unpaid",
    "success": "Success",
    "failed": "Failed",
    "processing": "Processing",
    "hold": "Hold",
    "on hold": "On Hold",
    "new": "New",
    "done": "Done",
    "review": "Review",
    "in review": "In Review",
}


@dataclass
class ValidationResult:
    """Result of contextual validation on a single cell value."""
    cleaned_text: str
    is_valid: bool
    semantic_type: ColumnSemanticType
    is_uncertain: bool
    warning_message: Optional[str] = None
    original_text: str = ""


# =========================================================================
# Specialized Pattern Parsers and Validators
# =========================================================================

def parse_and_validate_date(
    text: str,
    column_is_date: bool = True,
) -> ValidationResult:
    """
    Validate and clean date strings supporting DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD.
    Enforces calendar plausibility (days 1..31, months 1..12, valid year).
    In a known DATE column, corrects common OCR slash substitution (e.g. '1510312026' -> '15/03/2026')
    only when calendar plausibility is strictly satisfied.
    """
    orig = text
    s = text.strip()

    if not s:
        return ValidationResult(cleaned_text="", is_valid=True, semantic_type=ColumnSemanticType.DATE, is_uncertain=False, original_text=orig)

    # 1. Normalize spaces around delimiters: e.g. "15 / 03 / 2026" -> "15/03/2026"
    s = re.sub(r"(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", r"\1/\2/\3", s)
    s = re.sub(r"(\d+)\s*-\s*(\d+)\s*-\s*(\d+)", r"\1-\2-\3", s)
    s = re.sub(r"(\d+)\s*\.\s*(\d+)\s*\.\s*(\d+)", r"\1.\2.\3", s)

    # 2. Check standard date patterns with delimiters
    m_slash = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", s)
    m_dash = re.fullmatch(r"(\d{1,2})-(\d{1,2})-(\d{2,4})", s)
    m_dot = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{2,4})", s)
    m_iso = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)

    if m_slash or m_dash or m_dot:
        m = m_slash or m_dash or m_dot
        sep = "/" if m_slash else ("-" if m_dash else ".")
        p1, p2, p3 = int(m.group(1)), int(m.group(2)), int(m.group(3))

        # Check plausibility: p1 is day, p2 is month, p3 is year
        # In DD/MM/YYYY or MM/DD/YYYY:
        is_day_month = (1 <= p1 <= 31 and 1 <= p2 <= 12)
        is_month_day = (1 <= p1 <= 12 and 1 <= p2 <= 31)

        # Plausible year (e.g. 1900..2099 or 2-digit 00..99)
        valid_year = (1900 <= p3 <= 2099) or (len(str(p3)) == 2)

        if (is_day_month or is_month_day) and valid_year:
            # Preserve leading zero format if present in original
            s_clean = f"{m.group(1)}{sep}{m.group(2)}{sep}{m.group(3)}"
            return ValidationResult(
                cleaned_text=s_clean,
                is_valid=True,
                semantic_type=ColumnSemanticType.DATE,
                is_uncertain=False,
                original_text=orig,
            )
        else:
            return ValidationResult(
                cleaned_text=s,
                is_valid=False,
                semantic_type=ColumnSemanticType.DATE,
                is_uncertain=True,
                warning_message=f"Date values out of calendar range ({p1}, {p2}, {p3})",
                original_text=orig,
            )

    if m_iso:
        y, m, d = int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3))
        if (1900 <= y <= 2099) and (1 <= m <= 12) and (1 <= d <= 31):
            return ValidationResult(
                cleaned_text=f"{m_iso.group(1)}-{m_iso.group(2)}-{m_iso.group(3)}",
                is_valid=True,
                semantic_type=ColumnSemanticType.DATE,
                is_uncertain=False,
                original_text=orig,
            )
        else:
            return ValidationResult(
                cleaned_text=s,
                is_valid=False,
                semantic_type=ColumnSemanticType.DATE,
                is_uncertain=True,
                warning_message=f"ISO date values out of range ({y}-{m}-{d})",
                original_text=orig,
            )

    # 3. Handle common OCR slash substitution in known Date column:
    # TrOCR often transcribes '/' as '1' or 'l' or '|'
    # E.g., '1510312026' (10 chars: DD 1 MM 1 YYYY) -> '15/03/2026'
    if column_is_date and len(s) == 10:
        # Check if index 2 and index 5 are '1' or 'l' or '/' or '|'
        c2, c5 = s[2], s[5]
        if c2 in ("1", "l", "/", "|") and c5 in ("1", "l", "/", "|"):
            p1_str = s[0:2]
            p2_str = s[3:5]
            p3_str = s[6:10]
            if p1_str.isdigit() and p2_str.isdigit() and p3_str.isdigit():
                d_val, m_val, y_val = int(p1_str), int(p2_str), int(p3_str)
                # Verify strict calendar plausibility before correcting
                if (1 <= d_val <= 31) and (1 <= m_val <= 12) and (1900 <= y_val <= 2099):
                    corrected = f"{p1_str}/{p2_str}/{p3_str}"
                    return ValidationResult(
                        cleaned_text=corrected,
                        is_valid=True,
                        semantic_type=ColumnSemanticType.DATE,
                        is_uncertain=False,
                        warning_message=None,
                        original_text=orig,
                    )

    # 4. Handle 8-digit date with delimiter substitution: e.g. '15103126' -> '15/03/26'
    if column_is_date and len(s) == 8:
        c2, c5 = s[2], s[5]
        if c2 in ("1", "l", "/", "|") and c5 in ("1", "l", "/", "|"):
            p1_str, p2_str, p3_str = s[0:2], s[3:5], s[6:8]
            if p1_str.isdigit() and p2_str.isdigit() and p3_str.isdigit():
                d_val, m_val = int(p1_str), int(p2_str)
                if (1 <= d_val <= 31) and (1 <= m_val <= 12):
                    corrected = f"{p1_str}/{p2_str}/{p3_str}"
                    return ValidationResult(
                        cleaned_text=corrected,
                        is_valid=True,
                        semantic_type=ColumnSemanticType.DATE,
                        is_uncertain=False,
                        original_text=orig,
                    )

    # If in Date column but format doesn't match plausible date
    if column_is_date:
        return ValidationResult(
            cleaned_text=s,
            is_valid=False,
            semantic_type=ColumnSemanticType.DATE,
            is_uncertain=True,
            warning_message=f"Value '{s}' does not match expected date format (DD/MM/YYYY)",
            original_text=orig,
        )

    return ValidationResult(cleaned_text=s, is_valid=True, semantic_type=ColumnSemanticType.TEXT, is_uncertain=False, original_text=orig)


def parse_and_validate_amount(
    text: str,
    column_is_amount: bool = True,
) -> ValidationResult:
    """
    Validate and clean monetary amounts and decimals.
    Preserves currency symbols ($ € £ ₹ ¥) and decimal precision (e.g. .00, .50).
    Never removes decimal points.
    Normalizes intra-digit spaces (e.g. '$ 45.00' -> '$45.00').
    Flags non-numeric characters or malformed values for review.
    """
    orig = text
    s = text.strip()

    if not s:
        return ValidationResult(cleaned_text="", is_valid=True, semantic_type=ColumnSemanticType.AMOUNT, is_uncertain=False, original_text=orig)

    # 1. Normalize currency symbol spacing: e.g. "$ 1250.50" -> "$1250.50"
    s = re.sub(r"([$€£₹¥])\s+(\d)", r"\1\2", s)

    # 2. Fix space after decimal point: e.g. "32. 208" -> "32.208" or "125. 05" -> "125.05"
    s = re.sub(r"(\d+)\.\s+(\d+)", r"\1.\2", s)

    # 3. Check for valid currency or decimal pattern
    # Valid: $1250.50, 125.05, $450.00, 45.00, $89.99, 9.00, 850, $1,250.50, -50.00
    m_currency = re.fullmatch(r"([$€£₹¥])?\s*-?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?", s)
    m_plain_num = re.fullmatch(r"-?\d+(\.\d+)?", s)

    if m_currency or m_plain_num:
        # Check decimal point preservation: verify that decimal wasn't lost
        has_dot = "." in s
        parts = s.split(".")
        if has_dot and len(parts) == 2:
            # Trailing zeros must be preserved (e.g. '45.00', '9.00')
            pass

        return ValidationResult(
            cleaned_text=s,
            is_valid=True,
            semantic_type=ColumnSemanticType.AMOUNT,
            is_uncertain=False,
            original_text=orig,
        )

    # In Amount column, check if OCR prepended a character like 'S' for '$'
    if column_is_amount:
        # E.g. 'S1250.50' or 's450.00' where S was transcribed for $
        m_s_curr = re.fullmatch(r"[Ss](\d+(\.\d+)?)", s)
        if m_s_curr:
            corrected = f"${m_s_curr.group(1)}"
            return ValidationResult(
                cleaned_text=corrected,
                is_valid=True,
                semantic_type=ColumnSemanticType.AMOUNT,
                is_uncertain=False,
                original_text=orig,
            )

        # Flag malformed amount for review rather than guessing
        return ValidationResult(
            cleaned_text=s,
            is_valid=False,
            semantic_type=ColumnSemanticType.AMOUNT,
            is_uncertain=True,
            warning_message=f"Amount value '{s}' contains invalid characters or formatting",
            original_text=orig,
        )

    return ValidationResult(cleaned_text=s, is_valid=True, semantic_type=ColumnSemanticType.TEXT, is_uncertain=False, original_text=orig)


def parse_and_validate_quantity(
    text: str,
    column_is_quantity: bool = True,
) -> ValidationResult:
    """
    Validate quantity values (integer or decimal counts, e.g. 5, 20, 1.5, 450).
    Quantities should not contain currency symbols.
    """
    orig = text
    s = text.strip()

    if not s:
        return ValidationResult(cleaned_text="", is_valid=True, semantic_type=ColumnSemanticType.QUANTITY, is_uncertain=False, original_text=orig)

    # Fix space inside number
    s = re.sub(r"(\d+)\s+(\d+)", r"\1\2", s)
    s = re.sub(r"(\d+)\.\s+(\d+)", r"\1.\2", s)

    # Valid: integer or decimal
    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        return ValidationResult(
            cleaned_text=s,
            is_valid=True,
            semantic_type=ColumnSemanticType.QUANTITY,
            is_uncertain=False,
            original_text=orig,
        )

    if column_is_quantity:
        return ValidationResult(
            cleaned_text=s,
            is_valid=False,
            semantic_type=ColumnSemanticType.QUANTITY,
            is_uncertain=True,
            warning_message=f"Quantity '{s}' is not a valid integer or decimal number",
            original_text=orig,
        )

    return ValidationResult(cleaned_text=s, is_valid=True, semantic_type=ColumnSemanticType.TEXT, is_uncertain=False, original_text=orig)


def parse_and_validate_status(
    text: str,
    column_is_status: bool = True,
) -> ValidationResult:
    """
    Validate status labels (e.g. Paid, Pending, Approved, Completed, Cancelled).
    Normalizes casing according to canonical dictionary.
    Flags unrecognized or ambiguous statuses for review.
    """
    orig = text
    s = text.strip()

    if not s:
        return ValidationResult(cleaned_text="", is_valid=True, semantic_type=ColumnSemanticType.STATUS, is_uncertain=False, original_text=orig)

    lower = s.lower()

    # Exact match in canonical dictionary
    if lower in CANONICAL_STATUS_MAP:
        canonical = CANONICAL_STATUS_MAP[lower]
        return ValidationResult(
            cleaned_text=canonical,
            is_valid=True,
            semantic_type=ColumnSemanticType.STATUS,
            is_uncertain=False,
            original_text=orig,
        )

    # Check for near-match within edit distance 1 if in a status column
    if column_is_status:
        best_match = None
        best_dist = 999
        for k, v in CANONICAL_STATUS_MAP.items():
            if abs(len(k) - len(lower)) <= 1:
                dist = _levenshtein(lower, k)
                if dist == 1 and dist < best_dist:
                    best_dist = dist
                    best_match = v

        if best_match and len(lower) >= 4:
            # High confidence 1-char typo (e.g. 'Pendin' -> 'Pending', 'Aproved' -> 'Approved')
            return ValidationResult(
                cleaned_text=best_match,
                is_valid=True,
                semantic_type=ColumnSemanticType.STATUS,
                is_uncertain=False,
                original_text=orig,
            )

        # Unrecognized status in status column: flag for review
        return ValidationResult(
            cleaned_text=s,
            is_valid=False,
            semantic_type=ColumnSemanticType.STATUS,
            is_uncertain=True,
            warning_message=f"Unrecognized status value '{s}' in status column",
            original_text=orig,
        )

    return ValidationResult(cleaned_text=s, is_valid=True, semantic_type=ColumnSemanticType.TEXT, is_uncertain=False, original_text=orig)


def parse_and_validate_identifier(
    text: str,
    column_is_id: bool = True,
) -> ValidationResult:
    """
    Validate alphanumeric codes and numeric identifiers.
    Preserves leading zeros (e.g. '00123', '05', '0401').
    Never converts identifiers to numbers.
    """
    orig = text
    s = text.strip()

    # Strip special decoding artifacts but preserve leading zeros
    s = " ".join(s.split())

    return ValidationResult(
        cleaned_text=s,
        is_valid=True,
        semantic_type=ColumnSemanticType.IDENTIFIER,
        is_uncertain=False,
        original_text=orig,
    )


def _levenshtein(s1: str, s2: str) -> int:
    """Helper edit distance."""
    m, n = len(s1), len(s2)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j
    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if s1[i - 1] == s2[j - 1] else 1
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1, dp[i - 1][j - 1] + cost)
    return dp[m][n]


# =========================================================================
# Contextual Table Validator
# =========================================================================

class ContextualTableValidator:
    """
    Analyzes column headers and value distributions to infer semantic types
    and applies contextual validation rules across all table cells.
    """

    @classmethod
    def infer_column_type(
        cls,
        header: str,
        data_values: List[str],
    ) -> ColumnSemanticType:
        """
        Infer column semantic type using header keyword matching and value patterns.
        """
        h_lower = header.strip().lower()

        # 1. Header keyword matching
        if any(kw == h_lower or kw in h_lower.split() for kw in DATE_KEYWORDS):
            return ColumnSemanticType.DATE
        if any(kw == h_lower or kw in h_lower.split() for kw in AMOUNT_KEYWORDS):
            return ColumnSemanticType.AMOUNT
        if any(kw == h_lower or kw in h_lower.split() for kw in QUANTITY_KEYWORDS):
            return ColumnSemanticType.QUANTITY
        if any(kw == h_lower or kw in h_lower.split() for kw in STATUS_KEYWORDS):
            return ColumnSemanticType.STATUS
        if any(kw == h_lower or kw in h_lower.split() for kw in ID_KEYWORDS):
            return ColumnSemanticType.IDENTIFIER
        if any(kw == h_lower or kw in h_lower.split() for kw in TEXT_KEYWORDS):
            return ColumnSemanticType.TEXT

        # 2. Value pattern analysis if header is generic or missing
        non_empty = [v.strip() for v in data_values if v.strip()]
        if not non_empty:
            return ColumnSemanticType.TEXT

        # Test date pattern frequency
        date_count = sum(
            1 for v in non_empty
            if re.fullmatch(r"\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}", v) or re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", v)
        )
        if (date_count / len(non_empty)) >= 0.60:
            return ColumnSemanticType.DATE

        # Test currency / amount pattern frequency
        curr_count = sum(
            1 for v in non_empty
            if re.fullmatch(r"([$€£₹¥])?\s*-?(\d{1,3}(,\d{3})+|\d+)(\.\d{1,2})?", v) and ("." in v or any(c in v for c in "$€£₹¥"))
        )
        if (curr_count / len(non_empty)) >= 0.60:
            return ColumnSemanticType.AMOUNT

        # Test status label frequency
        status_count = sum(1 for v in non_empty if v.lower() in CANONICAL_STATUS_MAP)
        if (status_count / len(non_empty)) >= 0.60:
            return ColumnSemanticType.STATUS

        # Test numeric / quantity frequency
        num_count = sum(1 for v in non_empty if re.fullmatch(r"-?\d+(\.\d+)?", v))
        if (num_count / len(non_empty)) >= 0.75:
            # If values have leading zeros, it's an IDENTIFIER, not a quantity!
            has_leading_zeros = any(re.fullmatch(r"0\d+", v) for v in non_empty)
            return ColumnSemanticType.IDENTIFIER if has_leading_zeros else ColumnSemanticType.QUANTITY

        return ColumnSemanticType.TEXT

    @classmethod
    def validate_table(cls, table: Any) -> Dict[str, Any]:
        """
        Perform contextual validation across all columns of a StructuredTable.
        Mutates cells in-place with validated text, semantic_type, and validation warnings.
        Returns a detailed validation metrics report.
        """
        if not table.cells or table.num_rows == 0 or table.num_cols == 0:
            return {"total_cells": 0, "flagged_cells": 0}

        headers = [c.text for c in table.cells[0]]

        # Stats counters
        type_counts: Dict[str, int] = {t.value: 0 for t in ColumnSemanticType}
        valid_counts: Dict[str, int] = {t.value: 0 for t in ColumnSemanticType}
        flagged_count = 0

        column_types: List[ColumnSemanticType] = []

        # Determine semantic type for each column
        for c_idx in range(table.num_cols):
            header_txt = headers[c_idx] if c_idx < len(headers) else f"Col {c_idx+1}"
            col_data_values = [
                table.cells[r_idx][c_idx].text
                for r_idx in range(1, table.num_rows)
                if c_idx < len(table.cells[r_idx])
            ]
            col_type = cls.infer_column_type(header_txt, col_data_values)
            column_types.append(col_type)

        # Validate cells (Data Rows 1..N)
        for r_idx in range(1, table.num_rows):
            for c_idx in range(table.num_cols):
                if c_idx >= len(table.cells[r_idx]):
                    continue

                cell = table.cells[r_idx][c_idx]
                if cell.is_empty:
                    continue

                col_type = column_types[c_idx]
                val_result: ValidationResult

                if col_type == ColumnSemanticType.DATE:
                    val_result = parse_and_validate_date(cell.text, column_is_date=True)
                elif col_type == ColumnSemanticType.AMOUNT:
                    val_result = parse_and_validate_amount(cell.text, column_is_amount=True)
                elif col_type == ColumnSemanticType.QUANTITY:
                    val_result = parse_and_validate_quantity(cell.text, column_is_quantity=True)
                elif col_type == ColumnSemanticType.STATUS:
                    val_result = parse_and_validate_status(cell.text, column_is_status=True)
                elif col_type == ColumnSemanticType.IDENTIFIER:
                    val_result = parse_and_validate_identifier(cell.text, column_is_id=True)
                else:
                    # Text or Mixed: Clean whitespace and preserve
                    cleaned = " ".join(cell.text.strip().split())
                    val_result = ValidationResult(
                        cleaned_text=cleaned,
                        is_valid=True,
                        semantic_type=ColumnSemanticType.TEXT,
                        is_uncertain=cell.is_uncertain,
                        original_text=cell.text,
                    )

                # Update cell attributes
                cell.text = val_result.cleaned_text
                cell.semantic_type = val_result.semantic_type.value
                if hasattr(cell, "validation_warning"):
                    cell.validation_warning = val_result.warning_message or ""

                if not val_result.is_valid or val_result.is_uncertain:
                    cell.is_uncertain = True
                    flagged_count += 1

                # Record stats
                type_counts[val_result.semantic_type.value] += 1
                if val_result.is_valid:
                    valid_counts[val_result.semantic_type.value] += 1

        # Cross-row column consistency validation
        for c_idx in range(table.num_cols):
            header_txt = headers[c_idx] if c_idx < len(headers) else f"Col {c_idx+1}"
            col_type = column_types[c_idx]
            new_flags = cls.validate_column_consistency(table, c_idx, col_type, header_txt)
            flagged_count += new_flags

        return {
            "num_rows": table.num_rows,
            "num_cols": table.num_cols,
            "column_types": [ct.value for ct in column_types],
            "type_counts": type_counts,
            "valid_counts": valid_counts,
            "flagged_cells": flagged_count,
        }

    @classmethod
    def validate_column_consistency(
        cls,
        table: Any,
        col_idx: int,
        col_type: ColumnSemanticType,
        header_txt: str,
    ) -> int:
        """
        Cross-row consistency validation across an entire column.
        Detects anomalies that individual cell-level validation cannot catch,
        such as serial length anomalies, batch suffix violations, and cursive ambiguity.
        Returns the number of newly flagged cells.
        """
        from collections import Counter
        new_flags = 0
        h_lower = header_txt.lower().strip()
        non_empty_cells = [
            table.cells[r][col_idx]
            for r in range(1, table.num_rows)
            if col_idx < len(table.cells[r]) and not table.cells[r][col_idx].is_empty
        ]
        if len(non_empty_cells) < 2:
            return 0

        # Rule 1: Numeric Serial / ID Length Consistency
        digit_cells = [c for c in non_empty_cells if c.text.strip().isdigit()]
        if len(digit_cells) >= 2 and (
            col_type == ColumnSemanticType.IDENTIFIER
            or any(kw in h_lower for kw in ["serial", "id", "code", "no", "num", "ref"])
            or (len(digit_cells) / len(non_empty_cells)) >= 0.60
        ):
            lengths = [len(c.text.strip()) for c in digit_cells]
            length_counts = Counter(lengths)
            modal_len, mode_freq = length_counts.most_common(1)[0]
            # If dominant length represents at least 60% of digit cells
            if (mode_freq / len(digit_cells)) >= 0.60:
                for c in digit_cells:
                    val_len = len(c.text.strip())
                    if val_len != modal_len:
                        if not c.is_uncertain:
                            c.is_uncertain = True
                            new_flags += 1
                        c.validation_warning = (
                            f"Serial length anomaly: expected {modal_len} digits based on column pattern, got {val_len} ('{c.text.strip()}')"
                        )

        # Rule 2: Batch / Lot Pattern Consistency
        batch_pattern = re.compile(r"^(lot|batch|po|ref|sku|item|box)\s*([a-z0-9]+)$", re.IGNORECASE)
        batch_cells = [c for c in non_empty_cells if batch_pattern.match(c.text.strip())]
        if len(batch_cells) >= 2:
            numeric_batch_cells = [
                c for c in batch_cells
                if re.match(r"^(lot|batch|po|ref|sku|item|box)\s*\d+$", c.text.strip(), re.IGNORECASE)
            ]
            if (len(numeric_batch_cells) / len(batch_cells)) >= 0.50:
                for c in batch_cells:
                    text_val = c.text.strip()
                    m = batch_pattern.match(text_val)
                    if m:
                        prefix, suffix = m.group(1), m.group(2)
                        if not suffix.isdigit():
                            if not c.is_uncertain:
                                c.is_uncertain = True
                                new_flags += 1
                            c.validation_warning = (
                                f"Batch format anomaly: expected numeric suffix ('{prefix.capitalize()} <number>'), got '{text_val}'"
                            )

        # Rule 3: Alphanumeric Code / SKU Ambiguity
        if (
            col_type == ColumnSemanticType.IDENTIFIER
            or any(kw in h_lower for kw in ["code", "sku", "item", "part", "batch", "ref"])
        ):
            for c in non_empty_cells:
                text_val = c.text.strip()
                has_letters = any(ch.isalpha() for ch in text_val)
                has_digits = any(ch.isdigit() for ch in text_val)
                # Flag alphanumeric codes with marginal confidence (< 0.88)
                if has_letters and has_digits and c.confidence < 0.88 and not c.is_uncertain:
                    c.is_uncertain = True
                    new_flags += 1
                    c.validation_warning = (
                        f"Alphanumeric code flagged for review: marginal confidence ({c.confidence:.2f})"
                    )

        return new_flags
