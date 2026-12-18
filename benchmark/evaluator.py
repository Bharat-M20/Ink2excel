"""Benchmark evaluation metrics for OCR and table reconstruction."""

from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Tuple, Optional
import numpy as np

from ink2excel.core.table_reconstruction import StructuredTable


def levenshtein_distance(s1: str, s2: str) -> int:
    """Compute the Levenshtein edit distance between two strings."""
    m, n = len(s1), len(s2)
    dp = [[0] * (n + 1) for _ in range(m + 1)]

    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j

    for i in range(1, m + 1):
        for j in range(1, n + 1):
            if s1[i - 1] == s2[j - 1]:
                cost = 0
            else:
                cost = 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,       # deletion
                dp[i][j - 1] + 1,       # insertion
                dp[i - 1][j - 1] + cost  # substitution
            )

    return dp[m][n]


def compute_char_accuracy(predicted: str, ground_truth: str) -> float:
    """Compute normalized character recognition accuracy [0.0, 1.0]."""
    p = predicted.strip()
    g = ground_truth.strip()
    if not p and not g:
        return 1.0
    if not p or not g:
        return 0.0
    dist = levenshtein_distance(p.lower(), g.lower())
    max_len = max(len(p), len(g))
    return max(0.0, 1.0 - (dist / float(max_len)))


def compute_word_accuracy(predicted: str, ground_truth: str) -> float:
    """Compute word-level recognition accuracy [0.0, 1.0]."""
    p_words = predicted.strip().lower().split()
    g_words = ground_truth.strip().lower().split()
    if not p_words and not g_words:
        return 1.0
    if not p_words or not g_words:
        return 0.0

    # Word level edit distance
    m, n = len(p_words), len(g_words)
    dp = [[0] * (n + 1) for _ in range(m + 1)]
    for i in range(m + 1):
        dp[i][0] = i
    for j in range(n + 1):
        dp[0][j] = j

    for i in range(1, m + 1):
        for j in range(1, n + 1):
            cost = 0 if p_words[i - 1] == g_words[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost,
            )

    dist = dp[m][n]
    max_words = max(m, n)
    return max(0.0, 1.0 - (dist / float(max_words)))


@dataclass
class CellEvaluation:
    """Detailed evaluation of a single cell."""
    row: int
    col: int
    expected_text: str
    predicted_text: str
    is_exact_match: bool
    char_accuracy: float
    word_accuracy: float
    confidence: float
    is_uncertain: bool
    is_empty: bool


@dataclass
class BenchmarkCaseResult:
    """Comprehensive benchmark results for a single test document."""
    case_id: str
    name: str
    expected_mode: str
    predicted_mode: str
    mode_match: bool

    # Dimensions and structure
    expected_rows: int
    predicted_rows: int
    row_detection_accuracy: float

    expected_cols: int
    predicted_cols: int
    col_detection_accuracy: float

    table_structure_match: bool
    header_detection_accuracy: float
    cell_assignment_accuracy: float

    # Text recognition metrics
    mean_char_accuracy: float
    mean_word_accuracy: float
    exact_cell_matches: int
    total_expected_cells: int
    cell_match_rate: float

    # Confidence and uncertainty
    mean_confidence: float
    uncertain_cells_count: int
    uncertainty_precision: float
    uncertainty_recall: float

    # Timing
    total_time_seconds: float

    # Detailed discrepancies
    cells: List[CellEvaluation] = field(default_factory=list)
    failed_cells: List[CellEvaluation] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary for JSON serialization."""
        return asdict(self)


def evaluate_table_result(
    predicted_table: StructuredTable,
    ground_truth: Dict[str, Any],
    processing_time: float,
) -> BenchmarkCaseResult:
    """
    Evaluate predicted StructuredTable against ground truth dictionary.
    """
    case_id = ground_truth.get("id", "unknown")
    case_name = ground_truth.get("name", case_id)
    exp_mode = ground_truth.get("expected_mode", "ruled").lower()
    pred_mode = predicted_table.mode.lower()
    mode_match = (exp_mode == pred_mode)

    exp_grid: List[List[str]] = ground_truth.get("grid", [])
    exp_rows = len(exp_grid)
    exp_cols = len(exp_grid[0]) if exp_rows > 0 else 0

    pred_rows = predicted_table.num_rows
    pred_cols = predicted_table.num_cols

    row_acc = (min(exp_rows, pred_rows) / max(1, max(exp_rows, pred_rows))) if (exp_rows > 0 or pred_rows > 0) else 1.0
    col_acc = (min(exp_cols, pred_cols) / max(1, max(exp_cols, pred_cols))) if (exp_cols > 0 or pred_cols > 0) else 1.0
    structure_match = (exp_rows == pred_rows and exp_cols == pred_cols and mode_match)

    # Header evaluation (Row 0)
    exp_headers = exp_grid[0] if exp_rows > 0 else []
    header_matches = 0
    header_comparisons = max(1, len(exp_headers))
    for c_idx in range(min(len(exp_headers), pred_cols)):
        exp_h = exp_headers[c_idx].strip().lower()
        pred_h = predicted_table.data[0][c_idx].strip().lower() if pred_rows > 0 else ""
        if exp_h == pred_h or exp_h in pred_h or pred_h in exp_h:
            header_matches += 1
    header_acc = header_matches / float(header_comparisons)

    # Cell-by-cell evaluations
    cells_eval: List[CellEvaluation] = []
    failed_cells: List[CellEvaluation] = []
    char_accs: List[float] = []
    word_accs: List[float] = []
    confidences: List[float] = []
    exact_matches = 0

    # Uncertainty tracking
    uncertain_count = 0
    tp_uncertain = 0  # Flagged uncertain AND had an error
    fp_uncertain = 0  # Flagged uncertain BUT was exact match
    fn_uncertain = 0  # NOT flagged uncertain BUT had an error

    total_expected_cells = exp_rows * exp_cols

    for r in range(exp_rows):
        for c in range(exp_cols):
            exp_text = exp_grid[r][c]

            # Check if this cell exists in predicted
            if r < pred_rows and c < pred_cols:
                cell_info = predicted_table.cells[r][c]
                pred_text = cell_info.text
                confidence = float(cell_info.confidence)
                is_uncertain = bool(cell_info.is_uncertain)
                is_empty = bool(cell_info.is_empty)
            else:
                pred_text = ""
                confidence = 0.0
                is_uncertain = True
                is_empty = True

            c_acc = compute_char_accuracy(pred_text, exp_text)
            w_acc = compute_word_accuracy(pred_text, exp_text)
            is_exact = (exp_text.strip().lower() == pred_text.strip().lower())

            if is_exact:
                exact_matches += 1
            char_accs.append(c_acc)
            word_accs.append(w_acc)
            confidences.append(confidence)

            if is_uncertain:
                uncertain_count += 1
                if is_exact:
                    fp_uncertain += 1
                else:
                    tp_uncertain += 1
            else:
                if not is_exact:
                    fn_uncertain += 1

            cell_eval = CellEvaluation(
                row=r,
                col=c,
                expected_text=exp_text,
                predicted_text=pred_text,
                is_exact_match=is_exact,
                char_accuracy=c_acc,
                word_accuracy=w_acc,
                confidence=confidence,
                is_uncertain=is_uncertain,
                is_empty=is_empty,
            )
            cells_eval.append(cell_eval)

            if not is_exact:
                failed_cells.append(cell_eval)

    # Precision / Recall for uncertainty flagging
    uncertain_precision = (tp_uncertain / max(1, (tp_uncertain + fp_uncertain))) if uncertain_count > 0 else 1.0
    uncertain_recall = (tp_uncertain / max(1, (tp_uncertain + fn_uncertain))) if (tp_uncertain + fn_uncertain) > 0 else 1.0

    mean_char_acc = float(np.mean(char_accs)) if char_accs else 0.0
    mean_word_acc = float(np.mean(word_accs)) if word_accs else 0.0
    mean_conf = float(np.mean(confidences)) if confidences else 0.0
    cell_match_rate = (exact_matches / float(max(1, total_expected_cells)))

    cell_assignment_acc = (
        min(exact_matches, total_expected_cells) / float(max(1, total_expected_cells))
    )

    return BenchmarkCaseResult(
        case_id=case_id,
        name=case_name,
        expected_mode=exp_mode,
        predicted_mode=pred_mode,
        mode_match=mode_match,
        expected_rows=exp_rows,
        predicted_rows=pred_rows,
        row_detection_accuracy=row_acc,
        expected_cols=exp_cols,
        predicted_cols=pred_cols,
        col_detection_accuracy=col_acc,
        table_structure_match=structure_match,
        header_detection_accuracy=header_acc,
        cell_assignment_accuracy=cell_assignment_acc,
        mean_char_accuracy=mean_char_acc,
        mean_word_accuracy=mean_word_acc,
        exact_cell_matches=exact_matches,
        total_expected_cells=total_expected_cells,
        cell_match_rate=cell_match_rate,
        mean_confidence=mean_conf,
        uncertain_cells_count=uncertain_count,
        uncertainty_precision=uncertain_precision,
        uncertainty_recall=uncertain_recall,
        total_time_seconds=processing_time,
        cells=cells_eval,
        failed_cells=failed_cells,
    )
