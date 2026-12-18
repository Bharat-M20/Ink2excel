"""Tests for image loader and validation engine."""

import pytest
from pathlib import Path
from PIL import Image
from ink2excel.core.image_loader import (
    validate_image,
    load_pil_image,
    ImageValidationError,
    UnsupportedFormatError,
    CorruptedImageError,
    ImageSizeError,
)


@pytest.fixture
def sample_png(tmp_path: Path) -> Path:
    img_path = tmp_path / "valid_table.png"
    img = Image.new("RGB", (600, 400), color=(255, 255, 255))
    img.save(img_path, format="PNG")
    return img_path


@pytest.fixture
def sample_jpg(tmp_path: Path) -> Path:
    img_path = tmp_path / "valid_table.jpg"
    img = Image.new("RGB", (800, 600), color=(240, 240, 240))
    img.save(img_path, format="JPEG")
    return img_path


@pytest.fixture
def sample_too_small(tmp_path: Path) -> Path:
    img_path = tmp_path / "tiny.png"
    img = Image.new("RGB", (20, 20), color=(0, 0, 0))
    img.save(img_path, format="PNG")
    return img_path


@pytest.fixture
def empty_file(tmp_path: Path) -> Path:
    path = tmp_path / "empty.png"
    path.write_bytes(b"")
    return path


@pytest.fixture
def corrupted_file(tmp_path: Path) -> Path:
    path = tmp_path / "broken.jpg"
    path.write_bytes(b"NOT_AN_IMAGE_HEADER_GARBAGE_BYTES_123456789")
    return path


@pytest.fixture
def unsupported_file(tmp_path: Path) -> Path:
    path = tmp_path / "document.pdf"
    path.write_text("dummy pdf content")
    return path


def test_validate_valid_png(sample_png: Path):
    meta = validate_image(sample_png)
    assert meta.filename == "valid_table.png"
    assert meta.format == "PNG"
    assert meta.width == 600
    assert meta.height == 400
    assert meta.formatted_resolution == "600 × 400 px"
    assert meta.file_size_bytes > 0


def test_validate_valid_jpg(sample_jpg: Path):
    meta = validate_image(sample_jpg)
    assert meta.filename == "valid_table.jpg"
    assert meta.format == "JPEG"
    assert meta.width == 800
    assert meta.height == 600


def test_unsupported_format(unsupported_file: Path):
    with pytest.raises(UnsupportedFormatError) as exc_info:
        validate_image(unsupported_file)
    assert "Unsupported file format" in str(exc_info.value)


def test_empty_file(empty_file: Path):
    with pytest.raises(ImageSizeError) as exc_info:
        validate_image(empty_file)
    assert "empty" in str(exc_info.value)


def test_corrupted_file(corrupted_file: Path):
    with pytest.raises(CorruptedImageError) as exc_info:
        validate_image(corrupted_file)


def test_image_too_small(sample_too_small: Path):
    with pytest.raises(ImageSizeError) as exc_info:
        validate_image(sample_too_small)
    assert "too small" in str(exc_info.value)


def test_load_pil_image(sample_png: Path):
    img = load_pil_image(sample_png)
    assert isinstance(img, Image.Image)
    assert img.size == (600, 400)
    assert img.mode == "RGB"
