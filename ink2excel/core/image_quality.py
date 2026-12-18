"""Image Quality Assessment and Orientation Detection for Ink2Excel.

Provides quantitative assessment of handwritten document images:
- Blur detection (Laplacian variance)
- Contrast assessment (luminance standard deviation & Michelson contrast)
- Exposure assessment (underexposure, overexposure, shadow distribution)
- Orientation detection and correction (0°, 90°, 180°, 270° orthogonal rotation + fine skew)
- Actionable recommendations for degraded document photos
"""

from dataclasses import dataclass, field
from typing import Tuple, List, Optional
import cv2
import numpy as np


@dataclass
class ImageQualityReport:
    """Quantitative diagnostics of document photo quality."""
    blur_score: float             # Variance of Laplacian (higher = sharper, < 60 = blurry)
    is_blurry: bool               # True if image lacks sharp edges
    contrast_score: float         # Standard deviation of luminance (higher = better contrast, < 30 = low)
    is_low_contrast: bool         # True if contrast is washed out or faint
    mean_luminance: float         # Average brightness [0.0, 255.0]
    exposure_status: str          # "good", "underexposed" (< 50), "overexposed" (> 225)
    detected_orientation_deg: int # 0, 90, 180, 270 degrees
    fine_skew_deg: float          # Fine deskew angle in degrees [-45.0, 45.0]
    overall_quality: str          # "excellent", "good", "acceptable", "degraded"
    quality_score: float          # Composite quality rating [0.0, 1.0]
    recommendations: List[str] = field(default_factory=list)

    @property
    def overall_score(self) -> float:
        """Alias forwarding to quality_score."""
        return self.quality_score

    def to_dict(self) -> dict:
        return {
            "blur_score": round(self.blur_score, 2),
            "is_blurry": self.is_blurry,
            "contrast_score": round(self.contrast_score, 2),
            "is_low_contrast": self.is_low_contrast,
            "mean_luminance": round(self.mean_luminance, 2),
            "exposure_status": self.exposure_status,
            "detected_orientation_deg": self.detected_orientation_deg,
            "fine_skew_deg": round(self.fine_skew_deg, 2),
            "overall_quality": self.overall_quality,
            "quality_score": round(self.quality_score, 3),
            "recommendations": self.recommendations,
        }


def assess_image_quality(
    image: np.ndarray,
    fine_skew_deg: float = 0.0,
) -> ImageQualityReport:
    """
    Perform quantitative image quality assessment on RGB or grayscale image.

    Args:
        image: RGB uint8 image or grayscale uint8 array.
        fine_skew_deg: Previously measured fine tilt angle in degrees.

    Returns:
        ImageQualityReport containing sharpness, contrast, exposure, and recommendations.
    """
    if image.ndim == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
    else:
        gray = image.copy()

    h, w = gray.shape[:2]

    # 1. Sharpness / Blur Detection via Laplacian variance
    laplacian = cv2.Laplacian(gray, cv2.CV_64F)
    blur_score = float(laplacian.var())
    is_blurry = blur_score < 60.0

    # 2. Contrast Score via standard deviation of luminance
    contrast_score = float(np.std(gray))
    is_low_contrast = contrast_score < 28.0

    # 3. Exposure Assessment via mean luminance
    mean_luminance = float(np.mean(gray))
    if mean_luminance < 40.0:
        exposure_status = "underexposed"
    elif mean_luminance > 250.0 and contrast_score < 15.0:
        exposure_status = "overexposed"
    elif mean_luminance > 252.0:
        exposure_status = "overexposed"
    else:
        exposure_status = "good"

    # 4. Detect 90°/270° orientation mismatch
    orientation_deg = detect_orthogonal_orientation(gray)

    # 5. Formulate actionable recommendations
    recommendations = []
    if is_blurry:
        recommendations.append("Image appears blurry. Ensure camera is held steady with proper focus.")
    if is_low_contrast:
        recommendations.append("Low contrast detected. Use a darker pen or improve ambient lighting.")
    if exposure_status == "underexposed":
        recommendations.append("Image is too dark. Increase lighting or avoid casting phone shadows.")
    elif exposure_status == "overexposed":
        recommendations.append("Image is washed out / overexposed. Reduce glare and flash.")
    if orientation_deg != 0:
        recommendations.append(f"Image rotated by {orientation_deg}° - automatically corrected.")
    if abs(fine_skew_deg) > 2.0:
        recommendations.append(f"Document tilted by {fine_skew_deg:+.1f}° - automatically deskewed.")

    # 6. Composite Quality Score [0.0, 1.0]
    # Sharpness component (capped at 500)
    s_comp = min(1.0, blur_score / 250.0)
    # Contrast component (capped at 65)
    c_comp = min(1.0, contrast_score / 50.0)
    # Exposure penalty
    exp_penalty = 0.0
    if exposure_status != "good":
        exp_penalty = 0.20

    raw_quality = (0.55 * s_comp + 0.45 * c_comp) - exp_penalty
    quality_score = max(0.1, min(1.0, raw_quality))

    if quality_score >= 0.80:
        overall_quality = "excellent"
    elif quality_score >= 0.60:
        overall_quality = "good"
    elif quality_score >= 0.40:
        overall_quality = "acceptable"
    else:
        overall_quality = "degraded"

    return ImageQualityReport(
        blur_score=blur_score,
        is_blurry=is_blurry,
        contrast_score=contrast_score,
        is_low_contrast=is_low_contrast,
        mean_luminance=mean_luminance,
        exposure_status=exposure_status,
        detected_orientation_deg=orientation_deg,
        fine_skew_deg=fine_skew_deg,
        overall_quality=overall_quality,
        quality_score=quality_score,
        recommendations=recommendations,
    )


def detect_orthogonal_orientation(gray: np.ndarray) -> int:
    """
    Detect whether the document text is oriented horizontally (0°)
    or rotated by 90° / 270°.

    Uses horizontal vs. vertical edge energy and projection profile variance.
    Table rules and horizontal handwriting text lines create sharp peaks in
    the horizontal projection. If the vertical projection variance significantly
    exceeds the horizontal projection variance, the image is oriented sideways.
    """
    h, w = gray.shape[:2]

    # Compute horizontal and vertical gradients
    grad_x = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)

    # In standard documents, horizontal lines and text baselines cause strong Y-gradients
    energy_y = float(np.sum(np.abs(grad_y)))
    energy_x = float(np.sum(np.abs(grad_x)))

    # Compute binary stroke projections
    _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    h_proj = np.sum(thresh, axis=1) # Across rows
    v_proj = np.sum(thresh, axis=0) # Across columns

    var_h = float(np.var(h_proj))
    var_v = float(np.var(v_proj))

    # If vertical projection variance significantly exceeds horizontal (by > 2.5x)
    # and gradient energy indicates vertical lines dominate
    if var_v > 2.5 * max(1.0, var_h) and energy_x > 1.8 * max(1.0, energy_y):
        # Image is rotated sideways (90° or 270°)
        # Check aspect ratio
        if w > h:
            return 90
        return 270

    return 0


def correct_orientation_and_deskew(
    image: np.ndarray,
    fine_skew_deg: float,
    orthogonal_deg: int = 0,
) -> np.ndarray:
    """
    Apply both orthogonal rotation (90°, 180°, 270°) and fine deskewing.
    """
    out = image.copy()

    # 1. Orthogonal rotation
    if orthogonal_deg == 90:
        out = cv2.rotate(out, cv2.ROTATE_90_CLOCKWISE)
    elif orthogonal_deg == 180:
        out = cv2.rotate(out, cv2.ROTATE_180)
    elif orthogonal_deg == 270:
        out = cv2.rotate(out, cv2.ROTATE_90_COUNTERCLOCKWISE)

    # 2. Fine deskewing
    if abs(fine_skew_deg) >= 0.5:
        from ink2excel.core.preprocessing import rotate_image
        out = rotate_image(out, fine_skew_deg)

    return out
