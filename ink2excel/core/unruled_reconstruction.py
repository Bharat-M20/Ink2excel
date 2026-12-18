"""Advanced unruled table reconstruction engine for handwritten documents without grid lines.

Reconstructs structured 2D table grids using:
- Dynamic horizontal ink dilation and multi-word token fusion
- Vertical baseline grouping and ascender/descender normalization
- Multi-feature column clustering (left, center, right alignments)
- Optimal monotonic sequence alignment for accurate empty cell placement
- Adaptive spacing analysis without fixed column width assumptions
- Wide / merged heading detection
- Clear separation between token geometry/OCR and table reconstruction
"""

from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any
import numpy as np
import cv2

from ink2excel.core.table_detection import BoundingBox, CellInfo, TableLayout
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()


@dataclass
class UnruledToken:
    """Represents an atomic or fused multi-word ink token."""
    bbox: BoundingBox
    baseline_y: float
    text: str = ""
    confidence: float = 1.0
    is_empty: bool = False
    is_merged: bool = False
    colspan: int = 1


@dataclass
class UnruledRow:
    """Represents a row of tokens grouped by baseline alignment."""
    row_idx: int
    tokens: List[UnruledToken] = field(default_factory=list)
    avg_y: float = 0.0
    baseline_y: float = 0.0
    avg_h: float = 0.0
    min_x: int = 0
    max_x2: int = 0


@dataclass
class ColumnCluster:
    """Represents a detected table column with horizontal interval and alignment."""
    col_idx: int
    center_x: float
    left_x: float
    right_x: float
    min_x: float
    max_x2: float
    alignment: str = "left"  # "left", "right", "center"
    support_count: int = 0


class UnruledTableReconstructor:
    """
    Intelligent reconstruction engine for unruled handwritten tables.
    
    Transforms unruled binary text images or pre-extracted tokens into structured
    2D TableLayouts with accurate column assignments, multi-word cell fusion,
    empty-cell preservation, and column alignment detection.
    """

    def __init__(
        self,
        min_token_width: int = 6,
        min_token_height: int = 6,
        vertical_overlap_ratio: float = 0.35,
    ) -> None:
        self.min_token_width = min_token_width
        self.min_token_height = min_token_height
        self.vertical_overlap_ratio = vertical_overlap_ratio

    def reconstruct(self, inv_bin: np.ndarray) -> TableLayout:
        """
        Reconstruct 2D table grid from inverted binary image (foreground=255, background=0).
        """
        h_img, w_img = inv_bin.shape[:2]
        tokens = self._extract_raw_tokens(inv_bin)
        return self.reconstruct_from_tokens(tokens, (h_img, w_img))

    def reconstruct_from_tokens(
        self,
        tokens: List[UnruledToken],
        img_shape: Tuple[int, int],
    ) -> TableLayout:
        """
        Reconstruct 2D table grid from pre-extracted or OCR-recognized tokens.
        Separates table reconstruction geometry from OCR recognition.
        """
        h_img, w_img = img_shape

        if not tokens:
            boundary = BoundingBox(0, 0, w_img, h_img)
            return TableLayout(
                mode="unruled",
                num_rows=1,
                num_cols=1,
                cells=[CellInfo(row_idx=0, col_idx=0, bbox=boundary, is_empty=True)],
                boundary=boundary,
            )

        # 1. Group tokens into horizontal rows using vertical position and baseline similarity
        rows = self._group_tokens_into_rows(tokens)
        if not rows:
            boundary = BoundingBox(0, 0, w_img, h_img)
            return TableLayout(
                mode="unruled",
                num_rows=1,
                num_cols=1,
                cells=[CellInfo(row_idx=0, col_idx=0, bbox=boundary, is_empty=True)],
                boundary=boundary,
            )

        # 2. Fuse multi-word values within rows (distinguish intra-cell vs inter-column gaps)
        rows = self._fuse_multi_word_tokens(rows)

        # 3. Discover column boundaries, intervals, and alignments across rows
        column_clusters = self._discover_columns(rows, w_img)
        num_cols = len(column_clusters)
        if num_cols == 0:
            num_cols = 1
            column_clusters = [
                ColumnCluster(col_idx=0, center_x=w_img / 2.0, left_x=0, right_x=w_img, min_x=0, max_x2=w_img)
            ]

        # 4. Assign tokens to columns with monotonic optimal alignment (handles empty cells and merged headings)
        table_cells = self._assign_cells_to_grid(rows, column_clusters)

        # Compute overall table boundary
        min_x = min(t.bbox.x for r in rows for t in r.tokens) if any(r.tokens for r in rows) else 0
        min_y = min(t.bbox.y for r in rows for t in r.tokens) if any(r.tokens for r in rows) else 0
        max_x2 = max(t.bbox.x2 for r in rows for t in r.tokens) if any(r.tokens for r in rows) else w_img
        max_y2 = max(t.bbox.y2 for r in rows for t in r.tokens) if any(r.tokens for r in rows) else h_img

        layout = TableLayout(
            mode="unruled",
            num_rows=len(rows),
            num_cols=num_cols,
            cells=table_cells,
            boundary=BoundingBox(min_x, min_y, max_x2 - min_x, max_y2 - min_y),
        )

        logger.info(
            "Unruled table reconstruction: %d rows × %d cols (%d cells, %d empty, %d multi-col)",
            layout.num_rows,
            layout.num_cols,
            len(layout.cells),
            sum(1 for c in layout.cells if c.is_empty),
            sum(1 for c in layout.cells if c.colspan > 1),
        )
        return layout

    def reconstruct_from_boxes(
        self,
        boxes: List[BoundingBox],
        img_shape: Tuple[int, int],
        texts: Optional[List[str]] = None,
        confidences: Optional[List[float]] = None,
    ) -> TableLayout:
        """
        Convenience entrypoint converting BoundingBox instances to tokens.
        """
        tokens: List[UnruledToken] = []
        for idx, box in enumerate(boxes):
            text = texts[idx] if texts and idx < len(texts) else ""
            conf = confidences[idx] if confidences and idx < len(confidences) else 1.0
            baseline_y = box.y + 0.82 * box.h
            tokens.append(
                UnruledToken(
                    bbox=box,
                    baseline_y=baseline_y,
                    text=text,
                    confidence=conf,
                )
            )
        return self.reconstruct_from_tokens(tokens, img_shape)

    def _extract_raw_tokens(self, inv_bin: np.ndarray) -> List[UnruledToken]:
        """
        Extract ink blobs using a fine horizontal dilation kernel to connect
        adjacent letter strokes while leaving spaces between words open.
        Accurately estimates physical baseline from ink projection profiles.
        """
        h_img, w_img = inv_bin.shape[:2]

        # Use subtle dilation: 8px horizontally connects letters in cursive/print
        kernel_fine = cv2.getStructuringElement(cv2.MORPH_RECT, (8, 2))
        dilated = cv2.dilate(inv_bin, kernel_fine, iterations=1)

        contours, _ = cv2.findContours(dilated, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        tokens: List[UnruledToken] = []
        for c in contours:
            x, y, w, h = cv2.boundingRect(c)
            if w < self.min_token_width or h < self.min_token_height:
                continue
            if w > w_img * 0.98 or h > h_img * 0.4:
                continue

            # Calculate physical handwriting baseline using horizontal ink density
            crop = inv_bin[y:y + h, x:x + w]
            proj = np.sum(crop > 0, axis=1)
            # Baseline typically sits between 50% and 90% of bounding box height
            lower_half_start = int(0.5 * h)
            if lower_half_start < h and len(proj) > lower_half_start:
                sub_proj = proj[lower_half_start:]
                peak_idx = int(np.argmax(sub_proj))
                baseline_y = float(y + lower_half_start + peak_idx)
            else:
                baseline_y = float(y + 0.82 * h)

            bbox = BoundingBox(x, y, w, h)
            tokens.append(UnruledToken(bbox=bbox, baseline_y=baseline_y))

        return tokens

    def _group_tokens_into_rows(self, tokens: List[UnruledToken]) -> List[UnruledRow]:
        """
        Group tokens into rows based on vertical overlap and baseline similarity.
        """
        if not tokens:
            return []

        # Calculate median token height to establish vertical scale
        med_h = float(np.median([t.bbox.h for t in tokens])) if tokens else 25.0

        # Sort tokens primarily by baseline Y, secondarily by X
        sorted_tokens = sorted(tokens, key=lambda t: (t.baseline_y, t.bbox.x))

        grouped: List[List[UnruledToken]] = []
        for token in sorted_tokens:
            best_group = None
            best_diff = float("inf")

            for group in grouped:
                # Group metrics
                avg_base = sum(item.baseline_y for item in group) / len(group)
                diff = abs(token.baseline_y - avg_base)

                # Check vertical overlap
                has_overlap = any(
                    token.bbox.overlaps_vertically(item.bbox, min_overlap_ratio=self.vertical_overlap_ratio)
                    for item in group
                )

                # Two tokens belong to the same row if:
                # 1. They overlap vertically and baseline distance is within 0.75 * med_h, OR
                # 2. Their baselines are strongly aligned (< 0.45 * med_h)
                # Provided they do not heavily overlap horizontally (no stacked words in same cell)
                horizontal_collision = any(
                    token.bbox.overlaps_horizontally(item.bbox, min_overlap_ratio=0.6)
                    for item in group
                )

                if (has_overlap or diff <= 0.45 * med_h) and not horizontal_collision:
                    if diff < (0.75 * med_h) and diff < best_diff:
                        best_diff = diff
                        best_group = group

            if best_group is not None:
                best_group.append(token)
            else:
                grouped.append([token])

        # Construct UnruledRow objects
        rows: List[UnruledRow] = []
        for r_idx, g in enumerate(grouped):
            g.sort(key=lambda t: t.bbox.x)
            avg_y = sum(t.bbox.center_y for t in g) / len(g)
            avg_base = sum(t.baseline_y for t in g) / len(g)
            avg_h = sum(t.bbox.h for t in g) / len(g)
            min_x = min(t.bbox.x for t in g)
            max_x2 = max(t.bbox.x2 for t in g)
            rows.append(
                UnruledRow(
                    row_idx=r_idx,
                    tokens=g,
                    avg_y=avg_y,
                    baseline_y=avg_base,
                    avg_h=avg_h,
                    min_x=min_x,
                    max_x2=max_x2,
                )
            )

        # Sort all rows top-to-bottom by baseline Y
        rows.sort(key=lambda r: r.baseline_y)
        for idx, r in enumerate(rows):
            r.row_idx = idx

        return rows

    def _fuse_multi_word_tokens(self, rows: List[UnruledRow]) -> List[UnruledRow]:
        """
        Analyze horizontal gap distribution to differentiate between:
        - Small gaps: spaces between words in the same cell (e.g. "San Francisco", "Lead Developer")
        - Large gaps: whitespace columns between distinct table cells
        Fuses intra-cell multi-word tokens into a single cell token.
        """
        if not rows:
            return rows

        # Collect all positive horizontal gaps between consecutive tokens in every row
        intra_row_gaps: List[float] = []
        for r in rows:
            for i in range(len(r.tokens) - 1):
                gap = r.tokens[i + 1].bbox.x - r.tokens[i].bbox.x2
                if gap > 0:
                    intra_row_gaps.append(gap)

        med_h = float(np.median([r.avg_h for r in rows])) if rows else 25.0

        if intra_row_gaps:
            # Intra-word gaps vs column gaps
            sorted_gaps = sorted(intra_row_gaps)
            # Use 35th percentile to reflect typical word spacing
            p35 = sorted_gaps[int(len(sorted_gaps) * 0.35)]
            max_word_gap = max(18.0, min(55.0, max(p35 * 1.8, med_h * 0.95)))
        else:
            max_word_gap = max(20.0, med_h * 0.9)

        fused_rows: List[UnruledRow] = []
        for r in rows:
            if len(r.tokens) <= 1:
                fused_rows.append(r)
                continue

            fused_tokens: List[UnruledToken] = []
            curr = r.tokens[0]

            for next_tok in r.tokens[1:]:
                gap = next_tok.bbox.x - curr.bbox.x2
                if gap <= max_word_gap:
                    # Merge multi-word value into single token
                    merged_x = min(curr.bbox.x, next_tok.bbox.x)
                    merged_y = min(curr.bbox.y, next_tok.bbox.y)
                    merged_w = max(curr.bbox.x2, next_tok.bbox.x2) - merged_x
                    merged_h = max(curr.bbox.y2, next_tok.bbox.y2) - merged_y
                    merged_base = max(curr.baseline_y, next_tok.baseline_y)

                    merged_text = f"{curr.text} {next_tok.text}".strip() if curr.text or next_tok.text else ""
                    merged_conf = min(curr.confidence, next_tok.confidence)

                    curr = UnruledToken(
                        bbox=BoundingBox(merged_x, merged_y, merged_w, merged_h),
                        baseline_y=merged_base,
                        text=merged_text,
                        confidence=merged_conf,
                        is_merged=True,
                    )
                else:
                    fused_tokens.append(curr)
                    curr = next_tok

            fused_tokens.append(curr)
            r.tokens = fused_tokens
            fused_rows.append(r)

        return fused_rows

    def _discover_columns(self, rows: List[UnruledRow], w_img: int) -> List[ColumnCluster]:
        """
        Discover column positions by clustering horizontal spans and analyzing alignments.
        Uses anchor rows (multi-item rows) and filters wide spanning tokens to prevent distortion.
        """
        all_tokens = [t for r in rows for t in r.tokens]
        if not all_tokens:
            return []

        # Find median token width across all tokens
        med_w = float(np.median([t.bbox.w for t in all_tokens])) if all_tokens else 60.0
        med_h = float(np.median([r.avg_h for r in rows])) if rows else 25.0

        # Anchor tokens: tokens from rows with >= 2 items, excluding wide spanning tokens (> 2.5 * med_w)
        anchor_tokens = [
            t for r in rows if len(r.tokens) >= 2
            for t in r.tokens if t.bbox.w <= (2.5 * med_w)
        ]
        if not anchor_tokens:
            anchor_tokens = all_tokens

        # Adaptive minimum gap between column centers
        min_col_gap = max(40.0, med_h * 1.5)

        # Cluster X centers across anchor tokens
        x_centers = [t.bbox.center_x for t in anchor_tokens]
        center_clusters = self._cluster_1d(x_centers, min_gap=min_col_gap)

        if not center_clusters:
            return [ColumnCluster(col_idx=0, center_x=w_img / 2.0, left_x=0, right_x=w_img, min_x=0, max_x2=w_img)]

        # Refine cluster intervals by pooling all tokens assigned to each cluster
        clusters: List[ColumnCluster] = []
        for c_idx, cluster_center in enumerate(center_clusters):
            matched_tokens = []
            for t in all_tokens:
                # Do not assign wide spanning tokens to cluster boundary calculation
                if t.bbox.w > (2.5 * med_w):
                    continue
                closest_c = int(np.argmin([abs(t.bbox.center_x - cc) for cc in center_clusters]))
                if closest_c == c_idx:
                    matched_tokens.append(t)

            if matched_tokens:
                left_x = float(np.mean([t.bbox.x for t in matched_tokens]))
                right_x = float(np.mean([t.bbox.x2 for t in matched_tokens]))
                center_x = float(np.mean([t.bbox.center_x for t in matched_tokens]))
                min_x = float(min(t.bbox.x for t in matched_tokens))
                max_x2 = float(max(t.bbox.x2 for t in matched_tokens))

                # Determine alignment: left vs right vs center
                std_left = float(np.std([t.bbox.x for t in matched_tokens])) if len(matched_tokens) > 1 else 0.0
                std_right = float(np.std([t.bbox.x2 for t in matched_tokens])) if len(matched_tokens) > 1 else 0.0
                std_center = float(np.std([t.bbox.center_x for t in matched_tokens])) if len(matched_tokens) > 1 else 0.0

                if std_right < std_left and std_right < std_center:
                    alignment = "right"
                elif std_left <= std_right and std_left <= std_center:
                    alignment = "left"
                else:
                    alignment = "center"

                clusters.append(
                    ColumnCluster(
                        col_idx=c_idx,
                        center_x=center_x,
                        left_x=left_x,
                        right_x=right_x,
                        min_x=min_x,
                        max_x2=max_x2,
                        alignment=alignment,
                        support_count=len(matched_tokens),
                    )
                )
            else:
                clusters.append(
                    ColumnCluster(
                        col_idx=c_idx,
                        center_x=cluster_center,
                        left_x=cluster_center - 30,
                        right_x=cluster_center + 30,
                        min_x=cluster_center - 30,
                        max_x2=cluster_center + 30,
                    )
                )

        # Sort clusters left-to-right
        clusters.sort(key=lambda c: c.center_x)

        # Merge adjacent clusters that co-align (same left edge or horizontal overlap)
        # provided no single row contains distinct non-overlapping tokens in both
        merged_clusters: List[ColumnCluster] = []
        for c in clusters:
            if not merged_clusters:
                merged_clusters.append(c)
                continue

            prev = merged_clusters[-1]

            overlap = max(0.0, min(prev.max_x2, c.max_x2) - max(prev.min_x, c.min_x))
            left_diff = abs(prev.left_x - c.left_x)
            right_diff = abs(prev.right_x - c.right_x)

            # Check if any row has separate tokens assigned to prev and c
            has_two_separate_tokens = False
            for r in rows:
                assignments = [
                    int(np.argmin([abs(t.bbox.center_x - cl.center_x) for cl in clusters]))
                    for t in r.tokens
                ]
                if (prev.col_idx in assignments) and (c.col_idx in assignments):
                    has_two_separate_tokens = True
                    break

            should_merge = False
            if not has_two_separate_tokens:
                if overlap > 10.0:
                    should_merge = True
                elif left_diff <= 35.0:
                    should_merge = True
                elif right_diff <= 35.0:
                    should_merge = True

            if should_merge:
                tot_count = prev.support_count + c.support_count
                w_prev = prev.support_count / tot_count if tot_count > 0 else 0.5
                w_c = c.support_count / tot_count if tot_count > 0 else 0.5

                new_left = prev.left_x * w_prev + c.left_x * w_c
                new_right = prev.right_x * w_prev + c.right_x * w_c
                new_center = prev.center_x * w_prev + c.center_x * w_c
                new_min_x = min(prev.min_x, c.min_x)
                new_max_x2 = max(prev.max_x2, c.max_x2)

                merged_clusters[-1] = ColumnCluster(
                    col_idx=prev.col_idx,
                    center_x=new_center,
                    left_x=new_left,
                    right_x=new_right,
                    min_x=new_min_x,
                    max_x2=new_max_x2,
                    alignment=prev.alignment if prev.support_count >= c.support_count else c.alignment,
                    support_count=tot_count,
                )
            else:
                merged_clusters.append(c)

        for idx, c in enumerate(merged_clusters):
            c.col_idx = idx

        return merged_clusters

    def _assign_cells_to_grid(
        self,
        rows: List[UnruledRow],
        columns: List[ColumnCluster],
    ) -> List[CellInfo]:
        """
        Assign tokens to (row_idx, col_idx) using monotonic dynamic alignment.
        Recognizes rows with fewer entries, detects merged/wide heading regions,
        and keeps empty cells in their correct column positions.
        """
        num_cols = len(columns)
        all_cells: List[CellInfo] = []

        # Calculate column dividers (midpoints between adjacent columns)
        dividers = []
        for i in range(num_cols - 1):
            div = (columns[i].max_x2 + columns[i + 1].min_x) / 2.0
            dividers.append(div)

        for r_idx, r in enumerate(rows):
            tokens = r.tokens
            m = len(tokens)

            # Map from col_idx -> UnruledToken
            col_assignment: Dict[int, UnruledToken] = {}
            # Track column span for merged / wide cells
            col_spans: Dict[int, int] = {}

            if m == 0:
                # Completely empty row
                pass
            elif m == 1 and num_cols > 1:
                # Check if this single token is a merged/wide heading spanning across columns
                tok = tokens[0]
                first_col = int(np.argmin([abs(tok.bbox.x - c.left_x) for c in columns]))
                last_col = int(np.argmin([abs(tok.bbox.x2 - c.right_x) for c in columns]))
                if last_col > first_col and tok.bbox.w > 1.8 * (columns[0].max_x2 - columns[0].min_x):
                    # Spanning heading
                    span = last_col - first_col + 1
                    tok.colspan = span
                    col_assignment[first_col] = tok
                    col_spans[first_col] = span
                else:
                    # Single item matched to closest column
                    best_c = int(np.argmin([abs(tok.bbox.center_x - c.center_x) for c in columns]))
                    col_assignment[best_c] = tok
            elif m == num_cols:
                # Exact 1-to-1 match: tokens already ordered left-to-right
                for c_idx in range(num_cols):
                    col_assignment[c_idx] = tokens[c_idx]
            elif m < num_cols:
                # Row has FEWER entries than columns (e.g. empty cells)
                # Solve optimal monotonic matching via dynamic programming
                # DP[i][j] = min cost to assign tokens[0..i-1] to a subset of columns[0..j-1]
                dp = np.full((m + 1, num_cols + 1), float("inf"))
                choice = np.full((m + 1, num_cols + 1), -1, dtype=int)
                dp[0][0] = 0.0

                for j in range(1, num_cols + 1):
                    dp[0][j] = 0.0  # Skipping leading columns has 0 cost

                for i in range(1, m + 1):
                    tok = tokens[i - 1]
                    for j in range(1, num_cols + 1):
                        col = columns[j - 1]

                        # Cost to match tok to col:
                        if col.alignment == "left":
                            pos_diff = abs(tok.bbox.x - col.left_x)
                        elif col.alignment == "right":
                            pos_diff = abs(tok.bbox.x2 - col.right_x)
                        else:
                            pos_diff = abs(tok.bbox.center_x - col.center_x)

                        # Penalty if token is completely outside the column span
                        overlap = max(0, min(tok.bbox.x2, col.max_x2 + 25) - max(tok.bbox.x, col.min_x - 25))
                        span_penalty = 0.0 if overlap > 0 else 60.0

                        match_cost = pos_diff + span_penalty

                        # Option A: assign tok to col j
                        assign_cost = dp[i - 1][j - 1] + match_cost
                        # Option B: skip column j (leave column j empty)
                        skip_cost = dp[i][j - 1]

                        if assign_cost <= skip_cost:
                            dp[i][j] = assign_cost
                            choice[i][j] = 1  # Assigned
                        else:
                            dp[i][j] = skip_cost
                            choice[i][j] = 0  # Skipped col j

                # Backtrack optimal assignment
                curr_i = m
                curr_j = num_cols
                while curr_i > 0 and curr_j > 0:
                    if choice[curr_i][curr_j] == 1:
                        col_assignment[curr_j - 1] = tokens[curr_i - 1]
                        curr_i -= 1
                        curr_j -= 1
                    else:
                        curr_j -= 1
            else:
                # Row has MORE entries than columns (e.g. multi-word token that wasn't fused)
                # Assign each token to nearest column cluster and merge if collision occurs
                for tok in tokens:
                    best_c = int(np.argmin([abs(tok.bbox.center_x - c.center_x) for c in columns]))
                    if best_c in col_assignment:
                        existing = col_assignment[best_c]
                        mx = min(existing.bbox.x, tok.bbox.x)
                        my = min(existing.bbox.y, tok.bbox.y)
                        mw = max(existing.bbox.x2, tok.bbox.x2) - mx
                        mh = max(existing.bbox.y2, tok.bbox.y2) - my
                        mtext = f"{existing.text} {tok.text}".strip() if existing.text or tok.text else ""
                        col_assignment[best_c] = UnruledToken(
                            bbox=BoundingBox(mx, my, mw, mh),
                            baseline_y=max(existing.baseline_y, tok.baseline_y),
                            text=mtext,
                            confidence=min(existing.confidence, tok.confidence),
                            is_merged=True,
                        )
                    else:
                        col_assignment[best_c] = tok

            # Populate full row of CellInfo (assigned cells + empty placeholders)
            row_y = int(r.avg_y)
            row_h = int(r.avg_h) if r.avg_h > 0 else 24

            c_idx = 0
            while c_idx < num_cols:
                col = columns[c_idx]
                if c_idx in col_assignment:
                    tok = col_assignment[c_idx]
                    span = col_spans.get(c_idx, tok.colspan)
                    all_cells.append(
                        CellInfo(
                            row_idx=r_idx,
                            col_idx=c_idx,
                            bbox=tok.bbox,
                            text=tok.text,
                            confidence=tok.confidence,
                            raw_text=tok.text,
                            is_empty=tok.is_empty,
                            colspan=span,
                        )
                    )
                    # If this cell spans multiple columns, skip covered columns
                    if span > 1:
                        for skip_c in range(1, span):
                            if (c_idx + skip_c) < num_cols:
                                all_cells.append(
                                    CellInfo(
                                        row_idx=r_idx,
                                        col_idx=c_idx + skip_c,
                                        bbox=tok.bbox,
                                        text="",
                                        confidence=1.0,
                                        is_empty=True,
                                        colspan=1,
                                    )
                                )
                        c_idx += span - 1
                else:
                    # Create blank placeholder cell for empty cell
                    col_x = int(col.left_x)
                    col_w = int(max(40, col.right_x - col.left_x))
                    blank_bbox = BoundingBox(col_x, row_y - row_h // 2, col_w, row_h)
                    all_cells.append(
                        CellInfo(
                            row_idx=r_idx,
                            col_idx=c_idx,
                            bbox=blank_bbox,
                            is_empty=True,
                            text="",
                            confidence=1.0,
                        )
                    )
                c_idx += 1

        return all_cells

    @staticmethod
    def _cluster_1d(positions: List[float], min_gap: float) -> List[float]:
        """Cluster 1D points with proximity threshold."""
        if not positions:
            return []
        sorted_pos = sorted(positions)
        clusters = [[sorted_pos[0]]]
        for pos in sorted_pos[1:]:
            if (pos - clusters[-1][-1]) < min_gap:
                clusters[-1].append(pos)
            else:
                clusters.append([pos])
        return [float(np.mean(group)) for group in clusters]
