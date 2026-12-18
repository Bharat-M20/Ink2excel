"""Tests for UI upload and preview components."""

import os
import pytest
from pathlib import Path
from PIL import Image

# Ensure offscreen Qt platform
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from ink2excel.app import create_application
from ink2excel.ui.main_window import MainWindow
from ink2excel.ui.upload_widget import UploadWidget
from ink2excel.ui.preview_widget import PreviewWidget
from ink2excel.core.image_loader import validate_image


@pytest.fixture
def app():
    return create_application()


@pytest.fixture
def sample_image_file(tmp_path: Path) -> Path:
    img_path = tmp_path / "test_table.png"
    img = Image.new("RGB", (640, 480), color=(200, 220, 240))
    img.save(img_path, format="PNG")
    return img_path


def test_upload_widget_init(app):
    widget = UploadWidget()
    assert widget.select_button is not None
    assert widget.drop_area is not None
    assert widget.drop_area.acceptDrops() is True


def test_preview_widget_set_and_remove(app, sample_image_file: Path):
    meta = validate_image(sample_image_file)
    preview = PreviewWidget()

    preview.set_image(sample_image_file, meta)
    assert preview.current_image_path == sample_image_file
    assert preview.filename_label.text() == "test_table.png"
    assert "640 × 480 px" in preview.details_label.text()

    # Test remove
    removed_signals = []
    preview.remove_requested.connect(lambda: removed_signals.append(True))
    preview.remove_image()

    assert len(removed_signals) == 1
    assert preview.current_image_path is None


def test_main_window_upload_flow(app, sample_image_file: Path):
    window = MainWindow()
    assert window.stacked_widget.currentWidget() == window.upload_widget
    assert window.convert_btn.isEnabled() is False

    # Simulate selecting an image
    meta = validate_image(sample_image_file)
    window._on_image_selected(sample_image_file, meta)

    # Verify transition to preview view and button enabled
    assert window.stacked_widget.currentWidget() == window.preview_widget
    assert window.convert_btn.isEnabled() is True
    assert "Step 2" in window.step_label.text()
    assert "test_table.png" in window.status_bar.currentMessage()

    # Simulate clicking remove
    window._on_image_removed()

    # Verify transition back to upload view and button disabled
    assert window.stacked_widget.currentWidget() == window.upload_widget
    assert window.convert_btn.isEnabled() is False
    assert "Step 1" in window.step_label.text()

    window.close()
