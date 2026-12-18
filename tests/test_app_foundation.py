"""Phase 1 Foundation Tests."""

import os
import sys
import pytest
from pathlib import Path

# Set Qt to run headless for automated tests
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from ink2excel.utils.paths import (
    get_app_root,
    get_user_documents_dir,
    get_user_downloads_dir,
    get_default_output_dir,
    get_app_data_dir,
    get_models_dir,
)
from ink2excel.utils.logging_config import setup_logging
from ink2excel.ui.main_window import MainWindow
from ink2excel.app import create_application, setup_offline_environment


def test_paths():
    """Verify standard directories are resolved and created."""
    app_root = get_app_root()
    assert app_root.exists(), f"App root {app_root} does not exist"

    docs_dir = get_user_documents_dir()
    assert docs_dir.exists(), f"User Documents dir {docs_dir} does not exist"

    out_dir = get_default_output_dir()
    assert out_dir.exists(), f"Output dir {out_dir} does not exist"
    assert out_dir == get_user_downloads_dir()

    data_dir = get_app_data_dir()
    assert data_dir.exists(), f"App data dir {data_dir} does not exist"

    models_dir = get_models_dir()
    assert models_dir.exists(), f"Models dir {models_dir} does not exist"


def test_logging():
    """Verify logger initializes without error and can write log messages."""
    logger = setup_logging()
    assert logger is not None
    logger.info("Test log entry for Phase 1 verification.")


def test_offline_environment():
    """Verify offline flags are enforced."""
    setup_offline_environment()
    assert os.environ.get("HF_HUB_OFFLINE") == "1"
    assert os.environ.get("TRANSFORMERS_OFFLINE") == "1"


def test_main_window_launch():
    """Verify PySide6 application and MainWindow initialize properly."""
    app = create_application()
    assert app is not None
    assert app.applicationName() == "Ink2Excel"

    window = MainWindow()
    assert window is not None
    assert window.windowTitle() == "Ink2Excel"
    assert window.minimumWidth() >= 780
    assert window.minimumHeight() >= 520
    assert window.upload_widget is not None
    assert window.preview_widget is not None
    assert window.convert_btn is not None
    assert window.convert_btn.isEnabled() is False

    window.close()
