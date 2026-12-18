"""OpenCV image preprocessing pipeline for Ink2Excel.

Provides modular image transformations for handwriting and document analysis:
- Grayscale conversion
- Bilateral edge-preserving noise reduction
- Illumination normalization & contrast enhancement (CLAHE)
- Adaptive thresholding for layout/line detection
- Intelligent resizing preserving aspect ratio
- Rotation/skew detection and deskewing
- Dual-stream output: stroke-preserving enhanced stream for OCR and binary stream for structure detection.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Tuple, Optional, Any
import cv2
import numpy as np
from PIL import Image

# Operational bounds
MAX_IMAGE_DIMENSION: int = 2400
MIN_IMAGE_DIMENSION: int = 600
MAX_SKEW_CORRECTION_ANGLE: float = 45.0
MIN_SKEW_THRESHOLD_ANGLE: float = 0.5


@dataclass
class PreprocessingResult:
    """Container holding all stages of image preprocessing."""
    original: np.ndarray       # Original RGB image (unmodified)
    resized: np.ndarray        # Scaled RGB image (within operational bounds)
    grayscale: np.ndarray      # Single-channel grayscale image
    denoised: np.ndarray       # Edge-preserving denoised grayscale
    enhanced: np.ndarray       # Contrast-enhanced & shadow-normalized grayscale (for OCR)
    binarized: np.ndarray      # Clean binary image (black text on white, for line detection)
    deskewed: np.ndarray       # Deskewed enhanced image (for downstream table extraction)
    deskew_angle: float        # Detected skew angle in degrees
    scale_factor: float        # Scale factor applied to original image
    quality_report: Optional[Any] = None  # Quantitative ImageQualityReport (Phase 8H)

    @property
    def width(self) -> int:
        return self.resized.shape[1]

    @property
    def height(self) -> int:
        return self.resized.shape[0]


def load_image_as_rgb(image_source: Path | str | np.ndarray | Image.Image) -> np.ndarray:
    """Load image from path, PIL Image, or numpy array as a clean RGB uint8 array."""
    if isinstance(image_source, (str, Path)):
        path_str = str(image_source)
        # Using cv2.imdecode to safely support unicode file paths on Windows
        with open(path_str, "rb") as f:
            bytes_data = np.frombuffer(f.read(), dtype=np.uint8)
        bgr = cv2.imdecode(bytes_data, cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError(f"Could not decode image at path: {path_str}")
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    elif isinstance(image_source, Image.Image):
        return np.array(image_source.convert("RGB"))

    elif isinstance(image_source, np.ndarray):
        arr = image_source.copy()
        if arr.ndim == 2:
            return cv2.cvtColor(arr, cv2.COLOR_GRAY2RGB)
        elif arr.ndim == 3:
            if arr.shape[2] == 4:
                return cv2.cvtColor(arr, cv2.COLOR_RGBA2RGB)
            elif arr.shape[2] == 3:
                return arr
        raise ValueError(f"Unsupported numpy array shape: {arr.shape}")

    raise TypeError(f"Unsupported image source type: {type(image_source)}")


def resize_image_proportional(
    image: np.ndarray,
    max_dim: int = MAX_IMAGE_DIMENSION,
    min_dim: int = MIN_IMAGE_DIMENSION,
) -> Tuple[np.ndarray, float]:
    """
    Scale image so its largest dimension does not exceed max_dim,
    and its smallest dimension is at least min_dim (unless original is smaller).
    """
    h, w = image.shape[:2]
    max_side = max(h, w)
    min_side = min(h, w)

    scale = 1.0
    if max_side > max_dim:
        scale = max_dim / max_side
    elif min_side < min_dim and max_side * (min_dim / max_side) <= max_dim:
        scale = min_dim / min_side

    if abs(scale - 1.0) < 1e-3:
        return image.copy(), 1.0

    new_w = max(1, int(round(w * scale)))
    new_h = max(1, int(round(h * scale)))

    # Use INTER_AREA when downsampling, INTER_CUBIC when upsampling
    interpolation = cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC
    resized = cv2.resize(image, (new_w, new_h), interpolation=interpolation)
    return resized, scale


def to_grayscale(image_rgb: np.ndarray) -> np.ndarray:
    """Convert RGB image to single-channel uint8 grayscale."""
    if image_rgb.ndim == 2:
        return image_rgb.copy()
    return cv2.cvtColor(image_rgb, cv2.COLOR_RGB2GRAY)


def reduce_noise_bilateral(
    grayscale: np.ndarray,
    diameter: int = 5,
    sigma_color: float = 40.0,
    sigma_space: float = 40.0,
) -> np.ndarray:
    """
    Apply edge-preserving bilateral filter to eliminate paper grain and noise
    without blurring or degrading delicate handwritten ink strokes.
    """
    return cv2.bilateralFilter(grayscale, d=diameter, sigmaColor=sigma_color, sigmaSpace=sigma_space)


def enhance_contrast_illumination(
    grayscale: np.ndarray,
    clip_limit: float = 2.0,
    tile_grid_size: Tuple[int, int] = (8, 8),
) -> np.ndarray:
    """
    Normalize paper illumination and enhance contrast using CLAHE
    (Contrast Limited Adaptive Histogram Equalization).

    Eliminates shadows and uneven phone lighting while making faint ink
    strokes stand out clearly against uniform bright paper.
    """
    # Estimate background illumination using large morphological closing
    kernel_size = max(15, int(min(grayscale.shape[:2]) * 0.05))
    if kernel_size % 2 == 0:
        kernel_size += 1
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kernel_size, kernel_size))
    background = cv2.morphologyEx(grayscale, cv2.MORPH_CLOSE, kernel)
    # Prevent division by zero and noise explosion in deep shadow corners
    background = np.maximum(background, 20)

    # Normalize division to flatten lighting gradients
    normalized = cv2.divide(grayscale, background, scale=255)

    # Enhance local ink contrast with CLAHE
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid_size)
    enhanced = clahe.apply(normalized)
    return enhanced


def binarize_adaptive(
    enhanced: np.ndarray,
    block_size: int = 21,
    c_offset: int = 10,
) -> np.ndarray:
    """
    Produce clean binarized image for layout and table line detection.
    Returns uint8 array with values {0, 255} (text/lines are black 0, background is white 255).
    """
    if block_size % 2 == 0:
        block_size += 1

    binary = cv2.adaptiveThreshold(
        enhanced,
        maxValue=255,
        adaptiveMethod=cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        thresholdType=cv2.THRESH_BINARY,
        blockSize=block_size,
        C=c_offset,
    )
    return binary


def estimate_skew_angle(binary: np.ndarray) -> float:
    """
    Detect document tilt/skew angle in degrees using Hough Line Transform.
    Returns angle in range [-45.0, 45.0].
    """
    # Detect edges on inverted binary (lines/text are foreground white)
    inv_binary = cv2.bitwise_not(binary)
    edges = cv2.Canny(inv_binary, 50, 150, apertureSize=3)

    lines = cv2.HoughLinesP(
        edges,
        rho=1,
        theta=np.pi / 180.0,
        threshold=100,
        minLineLength=binary.shape[1] // 8,
        maxLineGap=20,
    )

    if lines is None or len(lines) == 0:
        return 0.0

    lines_arr = np.asarray(lines).reshape(-1, 4)
    angles = []
    for x1, y1, x2, y2 in lines_arr:
        dx = float(x2 - x1)
        dy = float(y2 - y1)
        if dx == 0:
            continue
        angle_deg = np.degrees(np.arctan2(dy, dx))
        # Keep horizontal-ish lines within +/- 45 degrees
        if -MAX_SKEW_CORRECTION_ANGLE <= angle_deg <= MAX_SKEW_CORRECTION_ANGLE:
            angles.append(angle_deg)

    if not angles:
        return 0.0

    median_angle = float(np.median(angles))
    return median_angle


def rotate_image(
    image: np.ndarray,
    angle_deg: float,
    border_color: Tuple[int, ...] = (255, 255, 255),
) -> np.ndarray:
    """
    Rotate image by angle_deg around its center, adjusting bounding box
    so no image corners are clipped.
    """
    if abs(angle_deg) < MIN_SKEW_THRESHOLD_ANGLE:
        return image.copy()

    h, w = image.shape[:2]
    center = (w / 2.0, h / 2.0)

    # Compute rotation matrix
    matrix = cv2.getRotationMatrix2D(center, angle_deg, 1.0)

    # Calculate new bounding dimensions
    cos_val = abs(matrix[0, 0])
    sin_val = abs(matrix[0, 1])
    new_w = int((h * sin_val) + (w * cos_val))
    new_h = int((h * cos_val) + (w * sin_val))

    # Adjust transformation matrix to center of new canvas
    matrix[0, 2] += (new_w / 2.0) - center[0]
    matrix[1, 2] += (new_h / 2.0) - center[1]

    # Fill empty border with white
    border_val = 255 if image.ndim == 2 else border_color
    rotated = cv2.warpAffine(
        image,
        matrix,
        (new_w, new_h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border_val,
    )
    return rotated


def preprocess_image(image_source: Path | str | np.ndarray | Image.Image) -> PreprocessingResult:
    """
    Execute full modular preprocessing pipeline on an input image:
    1. Load original RGB (preserved intact)
    2. Proportional resize
    3. Grayscale conversion
    4. Edge-preserving bilateral denoising
    5. Illumination normalization & CLAHE contrast enhancement
    6. Adaptive thresholding
    7. Skew estimation & deskewing

    Returns PreprocessingResult containing all intermediate and final outputs.
    """
    original_rgb = load_image_as_rgb(image_source)

    # 1. Proportional resizing
    resized_rgb, scale = resize_image_proportional(original_rgb)

    # 2. Grayscale conversion
    gray = to_grayscale(resized_rgb)

    # 3. Bilateral noise reduction (edge-preserving)
    denoised = reduce_noise_bilateral(gray)

    # 4. Illumination & contrast enhancement
    enhanced = enhance_contrast_illumination(denoised)

    # 5. Skew detection and correction
    # Preliminary binarization on enhanced image for Hough skew line detection
    prelim_bin = binarize_adaptive(enhanced)
    skew_angle = estimate_skew_angle(prelim_bin)

    if abs(skew_angle) >= MIN_SKEW_THRESHOLD_ANGLE:
        deskewed = rotate_image(enhanced, skew_angle, border_color=(255, 255, 255))
        # Binarize the deskewed enhanced image so layout lines and cells are perfectly level
        binarized = binarize_adaptive(deskewed)
    else:
        deskewed = enhanced.copy()
        binarized = prelim_bin

    # 6. Quantitative Image Quality Assessment (Phase 8H)
    from ink2excel.core.image_quality import assess_image_quality
    quality_report = assess_image_quality(gray, fine_skew_deg=skew_angle)

    return PreprocessingResult(
        original=original_rgb,
        resized=resized_rgb,
        grayscale=gray,
        denoised=denoised,
        enhanced=enhanced,
        binarized=binarized,
        deskewed=deskewed,
        deskew_angle=skew_angle,
        scale_factor=scale,
        quality_report=quality_report,
    )


def create_inspection_montage(result: PreprocessingResult) -> np.ndarray:
    """
    Generate a 2x2 comparison montage for visual inspection during development:
    [ Top-Left: Original ]     [ Top-Right: Enhanced (OCR stream) ]
    [ Bottom-Left: Denoised ]  [ Bottom-Right: Binarized (Layout stream) ]
    """
    target_h, target_w = 400, 500

    def prepare_tile(img: np.ndarray, title: str) -> np.ndarray:
        if img.ndim == 2:
            rgb = cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
        else:
            rgb = img.copy()
        tile = cv2.resize(rgb, (target_w, target_h), interpolation=cv2.INTER_AREA)

        # Draw banner at top of tile
        cv2.rectangle(tile, (0, 0), (target_w, 36), (40, 40, 40), -1)
        cv2.putText(
            tile,
            title,
            (12, 24),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (255, 255, 255),
            1,
            cv2.LINE_AA,
        )
        return tile

    t1 = prepare_tile(result.resized, "1. Original Resized")
    t2 = prepare_tile(result.enhanced, "2. Enhanced (Shadows Removed / OCR)")
    t3 = prepare_tile(result.denoised, "3. Bilateral Denoised Grayscale")
    t4 = prepare_tile(result.binarized, "4. Adaptive Binarized (Layout Detection)")

    top_row = np.hstack([t1, t2])
    bottom_row = np.hstack([t3, t4])
    montage = np.vstack([top_row, bottom_row])
    return montage


def remove_border_remnants(cell_crop: np.ndarray, border_margin: int = 5) -> np.ndarray:
    """
    Mask out thin remnants of table grid lines along the perimeter of the cell crop.
    Prevents border lines from bleeding into handwriting strokes and confusing the OCR model.
    """
    if cell_crop.size == 0:
        return cell_crop
    clean = cell_crop.copy()
    h, w = clean.shape[:2]
    bg_val = int(np.median(clean))

    if h > border_margin * 2 and w > border_margin * 2:
        # Top border
        if np.mean(clean[:border_margin, :]) < (bg_val - 25):
            clean[:border_margin, :] = bg_val
        # Bottom border
        if np.mean(clean[-border_margin:, :]) < (bg_val - 25):
            clean[-border_margin:, :] = bg_val
        # Left border
        if np.mean(clean[:, :border_margin]) < (bg_val - 25):
            clean[:, :border_margin] = bg_val
        # Right border
        if np.mean(clean[:, -border_margin:]) < (bg_val - 25):
            clean[:, -border_margin:] = bg_val

    return clean


def crop_cell_ink_robust(
    cell_crop: np.ndarray,
    padding: int = 14,
    min_height: int = 56,
) -> np.ndarray:
    """
    Extract tight ink bounding box from a cell crop with:
    - Border line suppression along crop perimeter
    - Clean background padding (14px) preventing character clipping
    - Bicubic resolution enhancement for small stroke heights (< 56px)
    """
    if cell_crop.size == 0:
        return cell_crop

    # 1. Suppress perimeter grid lines
    cleaned_crop = remove_border_remnants(cell_crop)

    gray = cleaned_crop if cleaned_crop.ndim == 2 else cv2.cvtColor(cleaned_crop, cv2.COLOR_RGB2GRAY)
    h_c, w_c = gray.shape[:2]
    median_val = float(np.median(gray))

    # Mask dark ink strokes
    ink_mask = (gray < (median_val - 28)).astype(np.uint8) * 255
    # Zero out outer 2 pixels to exclude boundary artifacts
    ink_mask[:2, :] = 0
    ink_mask[-2:, :] = 0
    ink_mask[:, :2] = 0
    ink_mask[:, -2:] = 0

    contours, _ = cv2.findContours(ink_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return cell_crop

    # Filter single-pixel noise specs
    valid_contours = [c for c in contours if cv2.contourArea(c) >= 6]
    if not valid_contours:
        valid_contours = contours

    x1 = max(0, min(cv2.boundingRect(c)[0] for c in valid_contours))
    y1 = max(0, min(cv2.boundingRect(c)[1] for c in valid_contours))
    x2 = min(w_c, max(cv2.boundingRect(c)[0] + cv2.boundingRect(c)[2] for c in valid_contours))
    y2 = min(h_c, max(cv2.boundingRect(c)[1] + cv2.boundingRect(c)[3] for c in valid_contours))

    ink_crop = cleaned_crop[y1:y2, x1:x2]
    h_ink, w_ink = ink_crop.shape[:2]

    if h_ink == 0 or w_ink == 0:
        return cell_crop

    # 2. Resolution enhancement for small strokes
    target_crop = ink_crop
    if h_ink < min_height:
        scale = min(3.0, max(1.5, min_height / float(h_ink)))
        new_w = int(w_ink * scale)
        new_h = int(h_ink * scale)
        target_crop = cv2.resize(ink_crop, (new_w, new_h), interpolation=cv2.INTER_CUBIC)

    # 3. Clean white padding
    bg_color = (255, 255, 255) if target_crop.ndim == 3 else 255
    padded = cv2.copyMakeBorder(
        target_crop,
        padding,
        padding,
        padding,
        padding,
        cv2.BORDER_CONSTANT,
        value=bg_color,
    )
    return padded


def enhance_crop_contrast_sharpen(img: np.ndarray) -> np.ndarray:
    """Enhance faint cursive strokes using subtle unsharp masking and CLAHE."""
    if img.size == 0:
        return img
    gray = img if img.ndim == 2 else cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(4, 4))
    enhanced = clahe.apply(gray)
    blurred = cv2.GaussianBlur(enhanced, (0, 0), sigmaX=1.0)
    unsharp = cv2.addWeighted(enhanced, 1.35, blurred, -0.35, 0)
    res = np.clip(unsharp, 0, 255).astype(np.uint8)
    if img.ndim == 3:
        return cv2.cvtColor(res, cv2.COLOR_GRAY2RGB)
    return res
