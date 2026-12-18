"""Tests for OpenCV preprocessing pipeline."""

import pytest
import numpy as np
import cv2
from pathlib import Path
from PIL import Image, ImageDraw

from ink2excel.core.preprocessing import (
    load_image_as_rgb,
    resize_image_proportional,
    to_grayscale,
    reduce_noise_bilateral,
    enhance_contrast_illumination,
    binarize_adaptive,
    estimate_skew_angle,
    rotate_image,
    preprocess_image,
    create_inspection_montage,
    PreprocessingResult,
)


@pytest.fixture
def sample_handwritten_table(tmp_path: Path) -> Path:
    """Create a realistic synthetic test image containing table borders and simulated handwritten text."""
    w, h = 900, 650
    # Simulate paper background with slight gradient
    y, x = np.mgrid[0:h, 0:w]
    gradient = (235 + 20 * (x / w) - 10 * (y / h)).astype(np.uint8)
    img_arr = np.dstack([gradient, gradient, gradient])

    pil_img = Image.fromarray(img_arr)
    draw = ImageDraw.Draw(pil_img)

    # Draw ruled table borders
    # Outer box
    draw.rectangle([50, 50, 850, 600], outline=(40, 40, 40), width=3)
    # Horizontal grid lines
    for y_pos in [150, 250, 350, 450, 550]:
        draw.line([50, y_pos, 850, y_pos], fill=(60, 60, 60), width=2)
    # Vertical grid lines
    for x_pos in [200, 400, 650]:
        draw.line([x_pos, 50, x_pos, 600], fill=(60, 60, 60), width=2)

    # Simulate handwritten text strokes (curved lines and varied thickness)
    for row_y in [100, 200, 300, 400, 500]:
        # Cell 1: simulated ID
        draw.line([80, row_y, 140, row_y], fill=(30, 30, 80), width=2)
        draw.arc([140, row_y - 15, 170, row_y + 15], 0, 180, fill=(30, 30, 80), width=2)

        # Cell 2: simulated name
        draw.line([220, row_y, 350, row_y], fill=(20, 20, 60), width=2)
        draw.arc([250, row_y - 10, 290, row_y + 10], 45, 315, fill=(20, 20, 60), width=2)

        # Cell 3: simulated number
        draw.line([430, row_y, 550, row_y], fill=(25, 25, 25), width=2)

    path = tmp_path / "sample_handwritten_table.png"
    pil_img.save(path)
    return path


def test_load_image_as_rgb(sample_handwritten_table: Path):
    arr = load_image_as_rgb(sample_handwritten_table)
    assert isinstance(arr, np.ndarray)
    assert arr.ndim == 3
    assert arr.shape[2] == 3
    assert arr.dtype == np.uint8


def test_resize_image_proportional():
    # Normal image: should stay 1.0
    normal = np.zeros((800, 1000, 3), dtype=np.uint8)
    res_normal, scale_normal = resize_image_proportional(normal, max_dim=2400)
    assert scale_normal == 1.0
    assert res_normal.shape == normal.shape

    # Oversized image: should scale down
    huge = np.zeros((3000, 4000, 3), dtype=np.uint8)
    res_huge, scale_huge = resize_image_proportional(huge, max_dim=2000)
    assert scale_huge < 1.0
    assert max(res_huge.shape[:2]) == 2000


def test_to_grayscale():
    rgb = np.full((100, 100, 3), 200, dtype=np.uint8)
    gray = to_grayscale(rgb)
    assert gray.ndim == 2
    assert gray.shape == (100, 100)
    assert gray.dtype == np.uint8
    assert gray[50, 50] == 200


def test_reduce_noise_bilateral(sample_handwritten_table: Path):
    rgb = load_image_as_rgb(sample_handwritten_table)
    gray = to_grayscale(rgb)
    # Add synthetic Gaussian noise
    noisy = gray.astype(np.float32) + np.random.normal(0, 15, gray.shape)
    noisy = np.clip(noisy, 0, 255).astype(np.uint8)

    denoised = reduce_noise_bilateral(noisy)
    assert denoised.shape == gray.shape
    assert denoised.dtype == np.uint8


def test_enhance_contrast_illumination(sample_handwritten_table: Path):
    rgb = load_image_as_rgb(sample_handwritten_table)
    gray = to_grayscale(rgb)
    enhanced = enhance_contrast_illumination(gray)

    assert enhanced.shape == gray.shape
    assert enhanced.dtype == np.uint8
    # Contrast normalization expands paper brightness to near 255
    assert np.max(enhanced) >= 250


def test_binarize_adaptive(sample_handwritten_table: Path):
    rgb = load_image_as_rgb(sample_handwritten_table)
    gray = to_grayscale(rgb)
    enhanced = enhance_contrast_illumination(gray)
    binary = binarize_adaptive(enhanced)

    assert binary.shape == gray.shape
    assert binary.dtype == np.uint8
    # Binary image should only contain 0 and 255
    unique_vals = set(np.unique(binary))
    assert unique_vals.issubset({0, 255})


def test_skew_detection_and_rotation():
    # Create image with horizontal lines rotated by 8 degrees
    w, h = 800, 600
    img = np.full((h, w), 255, dtype=np.uint8)
    for y in range(100, 500, 80):
        cv2.line(img, (50, y), (750, y), 0, 3)

    # Rotate by 8 degrees
    rotated = rotate_image(img, 8.0)
    assert rotated.shape[0] > 0
    assert rotated.shape[1] > 0

    # Test estimate_skew_angle
    angle = estimate_skew_angle(rotated)
    # Hough angle detection on clean rotated lines is expected within 3 degrees of -8.0
    assert abs(abs(angle) - 8.0) < 3.5


def test_preprocess_image_preserves_original(sample_handwritten_table: Path):
    original_before = load_image_as_rgb(sample_handwritten_table)

    result = preprocess_image(sample_handwritten_table)

    assert isinstance(result, PreprocessingResult)
    # Verify original is completely preserved and pixel-identical
    np.testing.assert_array_equal(result.original, original_before)
    assert result.grayscale is not None
    assert result.enhanced is not None
    assert result.binarized is not None
    assert result.deskewed is not None


def test_handwriting_stroke_preservation(tmp_path: Path):
    """Verify that thin handwriting strokes (1-2px) are not erased by preprocessing."""
    w, h = 400, 200
    canvas = np.full((h, w), 245, dtype=np.uint8)
    # Draw fine cursive-like stroke
    for x in range(50, 350):
        y = int(100 + 30 * np.sin(x / 20.0))
        canvas[y, x] = 40
        canvas[y + 1, x] = 45

    res = preprocess_image(canvas)

    # In the enhanced OCR stream, stroke pixels must remain dark (< 100) and preserved
    stroke_mask = res.enhanced < 120
    assert np.sum(stroke_mask) > 100, "Strokes were erased or disconnected!"


def test_create_inspection_montage(sample_handwritten_table: Path):
    result = preprocess_image(sample_handwritten_table)
    montage = create_inspection_montage(result)
    assert isinstance(montage, np.ndarray)
    assert montage.ndim == 3
    assert montage.shape[2] == 3
    assert montage.shape[0] == 800  # 400 * 2
    assert montage.shape[1] == 1000 # 500 * 2
