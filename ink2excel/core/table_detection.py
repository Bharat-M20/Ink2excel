"""Table and cell layout detection for ruled and unruled handwritten documents."""

from dataclasses import dataclass, field
from typing import List, Tuple, Optional, Dict, Any
import cv2
import numpy as np


@dataclass
class BoundingBox:
    """Bounding box coordinates for a document region or table cell."""
    x: int
    y: int
    w: int
    h: int

    @property
    def x2(self) -> int:
        return self.x + self.w

    @property
    def y2(self) -> int:
        return self.y + self.h

    @property
    def center_x(self) -> float:
        return self.x + self.w / 2.0

    @property
    def center_y(self) -> float:
        return self.y + self.h / 2.0

    @property
    def area(self) -> int:
        return self.w * self.h

    def overlaps_vertically(self, other: "BoundingBox", min_overlap_ratio: float = 0.4) -> bool:
        """Check if two boxes overlap significantly in the Y vertical dimension."""
        overlap_y = max(0, min(self.y2, other.y2) - max(self.y, other.y))
        min_h = min(self.h, other.h)
        if min_h == 0:
            return False
        return (overlap_y / min_h) >= min_overlap_ratio

    def overlaps_horizontally(self, other: "BoundingBox", min_overlap_ratio: float = 0.4) -> bool:
        """Check if two boxes overlap significantly in the X horizontal dimension."""
        overlap_x = max(0, min(self.x2, other.x2) - max(self.x, other.x))
        min_w = min(self.w, other.w)
        if min_w == 0:
            return False
        return (overlap_x / min_w) >= min_overlap_ratio

    def crop_from(self, image: np.ndarray, margin: int = 0) -> np.ndarray:
        """Crop region from an image with optional margin bounds clamping."""
        h_img, w_img = image.shape[:2]
        x1 = max(0, self.x - margin)
        y1 = max(0, self.y - margin)
        x2 = min(w_img, self.x2 + margin)
        y2 = min(h_img, self.y2 + margin)
        return image[y1:y2, x1:x2]


@dataclass
class CellInfo:
    """Represents a single cell candidate in the detected grid."""
    row_idx: int
    col_idx: int
    bbox: BoundingBox
    text: str = ""
    confidence: float = 1.0
    is_empty: bool = False
    is_uncertain: bool = False
    raw_text: str = ""
    colspan: int = 1
    rowspan: int = 1
    semantic_type: str = ""
    validation_warning: str = ""
    original_crop: Optional[Any] = None
    original_text: str = ""
    corrected_text: str = ""
    suggested_correction: str = ""
    correction_reason: str = ""
    correction_confidence: float = 0.0


@dataclass
class TableLayout:
    """Detected table layout containing cell grid and structure metadata."""
    mode: str                  # "ruled" or "unruled"
    num_rows: int
    num_cols: int
    cells: List[CellInfo]
    boundary: Optional[BoundingBox] = None

    def get_cell(self, row: int, col: int) -> Optional[CellInfo]:
        for c in self.cells:
            if c.row_idx == row and c.col_idx == col:
                return c
        return None

    def to_matrix(self) -> List[List[Optional[CellInfo]]]:
        matrix: List[List[Optional[CellInfo]]] = [
            [None for _ in range(self.num_cols)] for _ in range(self.num_rows)
        ]
        for c in self.cells:
            if 0 <= c.row_idx < self.num_rows and 0 <= c.col_idx < self.num_cols:
                matrix[c.row_idx][c.col_idx] = c
        return matrix


class TableDetector:
    """
    Detector for locating table structures, ruled grid lines, and unruled text alignments.
    """

    def __init__(
        self,
        min_cell_width: int = 30,
        min_cell_height: int = 15,
        line_min_length_ratio: float = 0.08,
    ) -> None:
        self.min_cell_width = min_cell_width
        self.min_cell_height = min_cell_height
        self.line_min_length_ratio = line_min_length_ratio

    def detect_layout(
        self,
        binarized: np.ndarray,
        force_mode: Optional[str] = None,
    ) -> TableLayout:
        """
        Analyze binarized document image and detect table layout (cells, rows, columns).

        Args:
            binarized: Inverted or standard binary image (values 0 or 255).
            force_mode: Optional "ruled" or "unruled" override.

        Returns:
            TableLayout containing segmented cells mapped to row and column indices.
        """
        # Ensure binary image has background=0, foreground=255 for morphological operations
        if np.mean(binarized) > 127:
            # White background, black lines -> invert
            inv_bin = cv2.bitwise_not(binarized)
        else:
            inv_bin = binarized.copy()

        # Check line density to determine mode
        has_lines, h_lines, v_lines = self._extract_lines(inv_bin)

        mode = force_mode
        if mode is None:
            mode = "ruled" if has_lines else "unruled"

        if mode == "ruled":
            layout = self._detect_ruled_table(inv_bin, h_lines, v_lines)
            if layout is not None and layout.num_rows > 0 and layout.num_cols > 0:
                return layout
            # Fall back to unruled mode if ruled detection finds no valid grid
            mode = "unruled"

        return self._detect_unruled_table(inv_bin)

    def _extract_lines(
        self,
        inv_bin: np.ndarray,
    ) -> Tuple[bool, np.ndarray, np.ndarray]:
        """
        Extract horizontal and vertical lines using morphological kernels.
        Returns: (has_significant_lines, horizontal_mask, vertical_mask)
        """
        h_img, w_img = inv_bin.shape[:2]

        # Horizontal kernel (width proportional to image width)
        h_kernel_len = max(20, int(w_img * self.line_min_length_ratio))
        h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_kernel_len, 1))
        h_lines = cv2.morphologyEx(inv_bin, cv2.MORPH_OPEN, h_kernel)

        # Vertical kernel (height proportional to image height)
        v_kernel_len = max(20, int(h_img * self.line_min_length_ratio))
        v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_kernel_len))
        v_lines = cv2.morphologyEx(inv_bin, cv2.MORPH_OPEN, v_kernel)

        # Check if enough line pixels are present to indicate a ruled table
        total_pixels = h_img * w_img
        h_pixel_ratio = np.sum(h_lines > 0) / float(total_pixels)
        v_pixel_ratio = np.sum(v_lines > 0) / float(total_pixels)

        has_significant_lines = (h_pixel_ratio > 0.003 and v_pixel_ratio > 0.002) or (h_pixel_ratio > 0.01)
        return has_significant_lines, h_lines, v_lines

    def _detect_ruled_table(
        self,
        inv_bin: np.ndarray,
        h_lines: np.ndarray,
        v_lines: np.ndarray,
    ) -> Optional[TableLayout]:
        """
        Mode A: Detect ruled tables using intersecting grid lines and cell contours.
        """
        # Close small gaps in handwritten lines along line directions
        h_kernel_gap = cv2.getStructuringElement(cv2.MORPH_RECT, (15, 1))
        h_bridged = cv2.morphologyEx(h_lines, cv2.MORPH_CLOSE, h_kernel_gap)

        v_kernel_gap = cv2.getStructuringElement(cv2.MORPH_RECT, (1, 15))
        v_bridged = cv2.morphologyEx(v_lines, cv2.MORPH_CLOSE, v_kernel_gap)

        # Combine horizontal and vertical lines into full table grid
        grid_mask = cv2.bitwise_or(h_bridged, v_bridged)

        # Connect junctions
        kernel_connect = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        grid_connected = cv2.dilate(grid_mask, kernel_connect, iterations=1)

        # Find external table boundary
        contours, _ = cv2.findContours(grid_connected, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None

        # Filter largest contour as main table
        valid_table_contours = [c for c in contours if cv2.contourArea(c) > 4000]
        if not valid_table_contours:
            return None

        largest_c = max(valid_table_contours, key=cv2.contourArea)
        tx, ty, tw, th = cv2.boundingRect(largest_c)
        table_boundary = BoundingBox(tx, ty, tw, th)

        # Find internal cell contours within the table grid
        # Invert grid mask to find closed white cell compartments
        cell_holes = cv2.bitwise_not(grid_connected)
        cell_contours, _ = cv2.findContours(cell_holes, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)

        cell_boxes: List[BoundingBox] = []
        for c in cell_contours:
            x, y, w, h = cv2.boundingRect(c)
            # Must be within table boundary and reasonable cell dimensions
            if (
                w >= self.min_cell_width
                and h >= self.min_cell_height
                and w < tw * 0.95
                and h < th * 0.95
                and x >= tx - 5
                and y >= ty - 5
                and (x + w) <= (tx + tw + 5)
                and (y + h) <= (ty + th + 5)
            ):
                cell_boxes.append(BoundingBox(x, y, w, h))

        if not cell_boxes:
            # Fallback: estimate rows from horizontal lines and cols from vertical lines
            return self._build_grid_from_lines(h_lines, v_lines, table_boundary)

        # Deduplicate and sort cells into rows and columns
        return self._cluster_cells_into_grid(cell_boxes, "ruled", table_boundary)

    def _build_grid_from_lines(
        self,
        h_lines: np.ndarray,
        v_lines: np.ndarray,
        table_boundary: BoundingBox,
    ) -> Optional[TableLayout]:
        """Fallback grid builder by calculating horizontal and vertical slice coordinates."""
        # Horizontal projections to find Y coordinates of horizontal lines
        y_proj = np.sum(h_lines[table_boundary.y : table_boundary.y2, table_boundary.x : table_boundary.x2], axis=1)
        # Vertical projections to find X coordinates of vertical lines
        x_proj = np.sum(v_lines[table_boundary.y : table_boundary.y2, table_boundary.x : table_boundary.x2], axis=0)

        # Find local peaks representing line positions
        y_peaks = self._find_projection_peaks(y_proj, min_dist=self.min_cell_height)
        x_peaks = self._find_projection_peaks(x_proj, min_dist=self.min_cell_width)

        if len(y_peaks) < 2 or len(x_peaks) < 2:
            return None

        # Convert back to absolute image coordinates
        y_coords = [table_boundary.y + p for p in y_peaks]
        x_coords = [table_boundary.x + p for p in x_peaks]

        cells: List[CellInfo] = []
        for r in range(len(y_coords) - 1):
            for c in range(len(x_coords) - 1):
                x = x_coords[c]
                y = y_coords[r]
                w = x_coords[c + 1] - x
                h = y_coords[r + 1] - y
                cells.append(CellInfo(row_idx=r, col_idx=c, bbox=BoundingBox(x, y, w, h)))

        return TableLayout(
            mode="ruled",
            num_rows=len(y_coords) - 1,
            num_cols=len(x_coords) - 1,
            cells=cells,
            boundary=table_boundary,
        )

    def _detect_unruled_table(self, inv_bin: np.ndarray) -> TableLayout:
        """
        Mode B: Detect unruled tables using the advanced UnruledTableReconstructor engine
        (multi-word token fusion, baseline similarity, column alignment clustering,
        and monotonic sequence alignment for empty cells).
        """
        from ink2excel.core.unruled_reconstruction import UnruledTableReconstructor
        reconstructor = UnruledTableReconstructor(
            min_token_width=max(6, self.min_cell_width // 4),
            min_token_height=max(6, self.min_cell_height // 3),
        )
        return reconstructor.reconstruct(inv_bin)

    def _cluster_cells_into_grid(
        self,
        boxes: List[BoundingBox],
        mode: str,
        table_boundary: BoundingBox,
    ) -> TableLayout:
        """Cluster extracted cell boxes into consistent (row, column) matrix."""
        # 1. Cluster rows by Y center
        boxes.sort(key=lambda b: (b.y, b.x))
        y_centers = [b.center_y for b in boxes]
        row_y_clusters = self._cluster_1d_positions(y_centers, min_gap=self.min_cell_height)

        # 2. Cluster columns by X center
        x_centers = [b.center_x for b in boxes]
        col_x_clusters = self._cluster_1d_positions(x_centers, min_gap=self.min_cell_width)

        num_rows = len(row_y_clusters)
        num_cols = len(col_x_clusters)

        cells: List[CellInfo] = []
        assigned_positions = set()

        for box in boxes:
            # Find closest row and col cluster
            r_idx = int(np.argmin([abs(box.center_y - ry) for ry in row_y_clusters]))
            c_idx = int(np.argmin([abs(box.center_x - cx) for cx in col_x_clusters]))

            key = (r_idx, c_idx)
            if key not in assigned_positions:
                cells.append(CellInfo(row_idx=r_idx, col_idx=c_idx, bbox=box))
                assigned_positions.add(key)

        return TableLayout(
            mode=mode,
            num_rows=num_rows,
            num_cols=num_cols,
            cells=cells,
            boundary=table_boundary,
        )

    @staticmethod
    def _cluster_1d_positions(positions: List[float], min_gap: float) -> List[float]:
        """Cluster 1D coordinates (centers) by proximity."""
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

    @staticmethod
    def _find_projection_peaks(projection: np.ndarray, min_dist: int) -> List[int]:
        """Find prominent line peak indices in 1D line projection array."""
        threshold = np.mean(projection) + 0.3 * np.std(projection)
        peaks = []
        last_peak = -min_dist
        for i in range(len(projection)):
            if projection[i] > threshold and (i - last_peak) >= min_dist:
                peaks.append(i)
                last_peak = i
        return peaks
