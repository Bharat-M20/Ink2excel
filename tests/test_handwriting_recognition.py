"""Tests for offline handwriting recognition service and model loader."""

import os
import pytest
import numpy as np
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# Set offline environment flags
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from ink2excel.models.model_loader import (
    ModelLoader,
    ModelNotFoundError,
    DEFAULT_MODEL_NAME,
)
from ink2excel.core.handwriting_recognition import (
    HandwritingRecognitionService,
    RecognitionResult,
    is_crop_blank,
    clean_recognized_text,
)


@pytest.fixture
def blank_crop() -> np.ndarray:
    """Create a completely blank white cell."""
    return np.full((60, 180, 3), 255, dtype=np.uint8)


@pytest.fixture
def sample_digit_crop(tmp_path: Path) -> Path:
    """Create an image crop with clean handwritten-style digits '2026'."""
    img = Image.new("RGB", (200, 70), color=(250, 250, 250))
    draw = ImageDraw.Draw(img)

    # Draw digit-like strokes
    # Draw '2'
    draw.arc([20, 15, 50, 45], 180, 360, fill=(20, 20, 40), width=3)
    draw.line([50, 30, 20, 55], fill=(20, 20, 40), width=3)
    draw.line([20, 55, 50, 55], fill=(20, 20, 40), width=3)

    # Draw '0'
    draw.ellipse([65, 18, 95, 55], outline=(20, 20, 40), width=3)

    # Draw '2'
    draw.arc([110, 15, 140, 45], 180, 360, fill=(20, 20, 40), width=3)
    draw.line([140, 30, 110, 55], fill=(20, 20, 40), width=3)
    draw.line([110, 55, 140, 55], fill=(20, 20, 40), width=3)

    # Draw '6'
    draw.arc([155, 15, 185, 55], 90, 270, fill=(20, 20, 40), width=3)
    draw.ellipse([155, 32, 185, 55], outline=(20, 20, 40), width=3)

    crop_path = tmp_path / "crop_digits.png"
    img.save(crop_path)
    return crop_path


def test_is_crop_blank(blank_crop: np.ndarray):
    assert is_crop_blank(blank_crop) is True

    # Empty 0-size array
    assert is_crop_blank(np.array([])) is True

    # Image with clear dark stroke
    crop_with_stroke = blank_crop.copy()
    crop_with_stroke[20:40, 50:120] = 30
    assert is_crop_blank(crop_with_stroke) is False


def test_clean_recognized_text():
    assert clean_recognized_text("<s>hello world</s>") == "hello world"
    assert clean_recognized_text("  line   item   ") == "line item"
    assert clean_recognized_text("<pad>45000") == "45000"
    assert clean_recognized_text("") == ""


def test_model_loader_local_check():
    from ink2excel.models.english_ocr import load_english_model, MODEL_PATH
    session, alphabet = load_english_model()
    assert session.get_providers() == ["CPUExecutionProvider"]
    assert session.get_session_options().intra_op_num_threads <= 2
    assert alphabet[1:-1] == MODEL_PATH.with_name("alphabet.txt").read_text(encoding="utf-8").splitlines()

    missing_loader = ModelLoader(model_name="non_existent_model_xyz", force_cpu=True)
    assert missing_loader.is_model_installed() is False
    with pytest.raises(ModelNotFoundError):
        missing_loader.load()


def test_handwriting_recognition_blank_crop(blank_crop: np.ndarray):
    service = HandwritingRecognitionService()
    result = service.recognize_crop(blank_crop)

    assert isinstance(result, RecognitionResult)
    assert result.is_empty is True
    assert result.text == ""
    assert result.confidence == 1.0


def test_handwriting_recognition_cpu_inference(sample_digit_crop: Path):
    """Verify offline CPU inference on sample handwritten crop."""
    service = HandwritingRecognitionService()
    crop_img = Image.open(sample_digit_crop)

    result = service.recognize_crop(crop_img)

    assert isinstance(result, RecognitionResult)
    assert result.is_empty is False
    assert result.confidence > 0.0
    # Model should produce recognized text without crashing
    assert isinstance(result.text, str)


def test_handwriting_recognition_batch(blank_crop: np.ndarray, sample_digit_crop: Path):
    """Verify batch recognition with a mix of blank and text crops."""
    service = HandwritingRecognitionService()
    crop_img = Image.open(sample_digit_crop)

    crops = [blank_crop, crop_img, blank_crop]
    results = service.recognize_crops_batch(crops)

    assert len(results) == 3
    assert results[0].is_empty is True
    assert results[1].is_empty is False
    assert results[2].is_empty is True
