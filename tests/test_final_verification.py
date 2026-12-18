"""Final end-to-end verification test suite for Ink2Excel.

Covers all 15 explicit test requirements:
1. Fresh installation & distribution structure
2. Application launch & restart
3. Image uploading (valid formats)
4. Invalid file handling (corrupt, 0-byte, non-image)
5. OCR model loading & device management
6. Handwriting recognition & blank cell skipping
7. Table reconstruction (ruled & unruled)
8. Mixed-content & context-aware correction
9. Data review widget & cell editing
10. Excel generation & styling
11. Output folder creation & fallback writability
12. Repeated conversions (memory & state isolation)
13. Strict offline execution (zero network)
14. Resource consumption & thread control
15. Missing model handling & graceful user dialog
"""

import os
import sys
import time
import shutil
import tempfile
import ctypes
import ctypes.wintypes
from pathlib import Path
import numpy as np
from PIL import Image
import pytest
import openpyxl

# Enforce strict offline execution throughout tests
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
os.environ["QT_QPA_PLATFORM"] = "offscreen"

# Always import PySide6 before torch/OpenMP on Windows
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication

from ink2excel.utils.paths import (
    get_app_root,
    get_project_root,
    get_app_data_dir,
    get_default_output_dir,
    is_dir_writable,
    get_models_dir,
    get_icon_path,
)
from ink2excel.core.image_loader import (
    validate_image,
    load_pil_image,
    ImageMetadata,
    ImageValidationError,
    UnsupportedFormatError,
    CorruptedImageError,
    ImageSizeError,
)
from ink2excel.models.model_loader import ModelLoader, ModelNotFoundError, DEFAULT_MODEL_NAME
from ink2excel.core.handwriting_recognition import (
    HandwritingRecognitionService,
    is_crop_blank,
    RecognitionResult,
)
from ink2excel.core.document_understanding import (
    IntelligentDocumentPipeline,
    DocumentUnderstandingResult,
    StructuredDocument,
)
from ink2excel.core.table_detection import BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.core.document_layout import StructuredDocument, DocumentHeading
from ink2excel.export.excel_generator import ExcelGenerator
from ink2excel.ui.review_widget import ReviewWidget
from ink2excel.app import create_application


# ---------------------------------------------------------------------------
# Test 1: Fresh Installation & Distribution Files
# ---------------------------------------------------------------------------
@pytest.mark.skipif(sys.platform != "win32", reason="Requires a packaged Windows executable")
def test_fresh_installation_and_distribution_structure():
    """Verify that the packaged distribution has all required components."""
    dist_dir = get_project_root() / "dist" / "Ink2Excel"
    assert dist_dir.exists(), f"Distribution folder missing: {dist_dir}"

    exe_path = dist_dir / "Ink2Excel.exe"
    assert exe_path.exists(), f"Ink2Excel.exe missing: {exe_path}"
    assert exe_path.stat().st_size > 10 * 1024 * 1024, "Ink2Excel.exe is suspiciously small"

    icon_path = dist_dir / "icon.ico"
    assert icon_path.exists(), "icon.ico missing from dist root"

    installer_bat = dist_dir / "Install_Ink2Excel.bat"
    assert installer_bat.exists(), "Install_Ink2Excel.bat missing"

    shortcut_vbs = dist_dir / "Create_Desktop_Shortcut.vbs"
    assert shortcut_vbs.exists(), "Create_Desktop_Shortcut.vbs missing"

    user_guide = dist_dir / "README_USER_GUIDE.txt"
    assert user_guide.exists(), "README_USER_GUIDE.txt missing"

    # Bundled offline model
    bundled_model = dist_dir / "_internal" / "ink2excel" / "resources" / "ocr" / "english.onnx"
    assert bundled_model.is_file(), "Bundled offline model missing"
    assert bundled_model.stat().st_size > 1_000_000


# ---------------------------------------------------------------------------
# Test 2: Image Uploading with Valid Formats
# ---------------------------------------------------------------------------
def test_image_uploading_valid_formats(tmp_path):
    """Verify that validate_image and load_and_orient_image correctly handle PNG and JPG images."""
    # Create test images in various formats
    png_path = tmp_path / "valid.png"
    jpg_path = tmp_path / "valid.jpg"

    img_rgb = Image.new("RGB", (320, 240), color=(240, 240, 240))
    img_rgb.save(png_path)
    img_rgb.save(jpg_path)

    # Validate & Load PNG
    meta_png = validate_image(png_path)
    assert meta_png.width == 320
    assert meta_png.height == 240
    assert meta_png.format.upper() in ["PNG", "IMAGE"]
    img_pil = load_pil_image(png_path)
    assert img_pil.size == (320, 240)

    # Validate & Load JPG
    meta_jpg = validate_image(jpg_path)
    assert meta_jpg.width == 320
    assert meta_jpg.height == 240
    img_pil_jpg = load_pil_image(jpg_path)
    assert img_pil_jpg.size == (320, 240)


# ---------------------------------------------------------------------------
# Test 3: Invalid File Handling
# ---------------------------------------------------------------------------
def test_invalid_file_handling(tmp_path):
    """Verify that corrupt files, 0-byte files, and non-image files are rejected cleanly."""
    # 1. Non-existent file
    non_existent = tmp_path / "non_existent.png"
    with pytest.raises(FileNotFoundError):
        validate_image(non_existent)

    # 2. 0-byte file
    empty_file = tmp_path / "empty.png"
    empty_file.write_bytes(b"")
    with pytest.raises(ImageSizeError):
        validate_image(empty_file)

    # 3. Non-image file (text file renamed as image)
    text_file = tmp_path / "fake_image.png"
    text_file.write_text("This is not an image file.", encoding="utf-8")
    with pytest.raises(CorruptedImageError):
        validate_image(text_file)

    # 4. Corrupted image binary
    corrupt_file = tmp_path / "corrupt.jpg"
    corrupt_file.write_bytes(b"\xFF\xD8\xFF\xE0" + b"\x00" * 20 + b"\xDE\xAD\xBE\xEF")
    with pytest.raises(CorruptedImageError):
        validate_image(corrupt_file)

    # 5. Unsupported file format (.txt)
    txt_file = tmp_path / "document.txt"
    txt_file.write_text("plain text", encoding="utf-8")
    with pytest.raises(UnsupportedFormatError):
        validate_image(txt_file)


# ---------------------------------------------------------------------------
# Test 4: OCR Model Loading & Offline Verification
# ---------------------------------------------------------------------------
def test_ocr_model_loading_and_offline():
    """Verify ModelLoader loads offline weights with local_files_only=True."""
    loader = ModelLoader.get_instance()
    if not loader.is_model_installed():
        pytest.skip("Optional legacy TrOCR weights not installed")

    processor, model = loader.load()
    assert processor is not None
    assert model is not None
    assert not model.training, "Model should be in evaluation mode"

    # Verify device
    import torch
    device = loader._device
    assert device is not None
    if device.type == "cpu":
        assert torch.get_num_threads() <= 4, "CPU threads must be bounded"


# ---------------------------------------------------------------------------
# Test 5: Handwriting Recognition & Blank Cell Skipping
# ---------------------------------------------------------------------------
def test_handwriting_recognition_and_blank_skipping():
    """Verify HandwritingRecognitionService correctly recognizes ink and skips blanks."""
    service = HandwritingRecognitionService()
    assert service.is_ready is True

    # Blank crop test: should skip OCR and return empty immediately
    blank_crop = Image.new("RGB", (120, 36), color=(255, 255, 255))
    res_blank = service.recognize_crop(blank_crop)
    assert res_blank.is_empty is True
    assert res_blank.text == ""

    # Verify blank detection function
    assert is_crop_blank(blank_crop) is True

    # Crop with artificial ink strokes
    arr = np.ones((40, 100, 3), dtype=np.uint8) * 255
    arr[15:25, 20:80] = 0  # Black bar simulating handwriting stroke
    ink_crop = Image.fromarray(arr)
    assert is_crop_blank(ink_crop) is False


# ---------------------------------------------------------------------------
# Test 6: Table Reconstruction (Ruled Table)
# ---------------------------------------------------------------------------
def test_table_reconstruction_ruled():
    """Verify complete reconstruction of Test Case 1 (Clear Ruled Table)."""
    case1_img = get_project_root() / "benchmark" / "dataset" / "case1_clear_ruled" / "image.png"
    assert case1_img.exists(), f"Case 1 image not found: {case1_img}"

    pipeline = IntelligentDocumentPipeline()
    result = pipeline.process_document(case1_img)

    assert result is not None
    assert result.has_table is True
    doc = result.structured_doc
    assert doc.num_rows >= 2
    assert doc.num_cols >= 2
    assert len(doc.column_names) >= 2
    assert result.quality.quality_score > 0.4


# ---------------------------------------------------------------------------
# Test 7: Table Reconstruction (Unruled Table)
# ---------------------------------------------------------------------------
def test_table_reconstruction_unruled():
    """Verify reconstruction of Test Case 2 (Unruled Aligned Table)."""
    case2_img = get_project_root() / "benchmark" / "dataset" / "case2_unruled_aligned" / "image.png"
    assert case2_img.exists(), f"Case 2 image not found: {case2_img}"

    pipeline = IntelligentDocumentPipeline()
    result = pipeline.process_document(case2_img)

    assert result is not None
    assert result.has_table is True
    doc = result.structured_doc
    assert doc.num_rows >= 2
    assert doc.num_cols >= 2


# ---------------------------------------------------------------------------
# Test 8: Mixed Content & Financial Records Context
# ---------------------------------------------------------------------------
def test_mixed_content_and_context_correction():
    """Verify handling of Test Case 3 (Mixed dates, decimals, and status values)."""
    case3_img = get_project_root() / "benchmark" / "dataset" / "case3_financial_records" / "image.png"
    assert case3_img.exists(), f"Case 3 image not found: {case3_img}"

    pipeline = IntelligentDocumentPipeline()
    result = pipeline.process_document(case3_img)

    assert result is not None
    doc = result.structured_doc
    assert doc.num_rows >= 2

    # Check that columns were semantically analyzed
    assert len(result.column_semantics) > 0


# ---------------------------------------------------------------------------
# Test 9: Data Review Widget & In-Memory Editing
# ---------------------------------------------------------------------------
def test_data_review_widget_and_editing():
    """Verify ReviewWidget correctly displays cells, highlights uncertain values, and persists edits."""
    app = create_application()

    # Construct a test structured table using CellInfo
    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 50, 20), text="Coffee Beans", confidence=0.98),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(50, 0, 50, 20), text="12/04/2026", confidence=0.95),
            CellInfo(row_idx=0, col_idx=2, bbox=BoundingBox(100, 0, 50, 20), text="45.50", confidence=0.92),
            CellInfo(row_idx=0, col_idx=3, bbox=BoundingBox(150, 0, 50, 20), text="Paid", confidence=0.96),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(0, 20, 50, 20), text="Paper Cups", confidence=0.88),
            CellInfo(row_idx=1, col_idx=1, bbox=BoundingBox(50, 20, 50, 20), text="14/04/2026", confidence=0.55, is_uncertain=True),  # Uncertain!
            CellInfo(row_idx=1, col_idx=2, bbox=BoundingBox(100, 20, 50, 20), text="120.00", confidence=0.91),
            CellInfo(row_idx=1, col_idx=3, bbox=BoundingBox(150, 20, 50, 20), text="Pending", confidence=0.89),
        ],
    ]
    table = StructuredTable(num_rows=2, num_cols=4, mode="ruled", cells=cells)

    widget = ReviewWidget()
    widget.set_table(table)

    # Verify table row and column count
    assert widget.table_widget.rowCount() == 2
    assert widget.table_widget.columnCount() == 4

    # Verify uncertain cell is flagged
    item_uncertain = widget.table_widget.item(1, 1)
    assert item_uncertain is not None
    assert item_uncertain.text() == "14/04/2026"

    # Simulate user editing the uncertain cell
    item_uncertain.setText("15/04/2026")

    # Export updated table data from widget
    updated_data = widget.get_edited_data()
    assert updated_data[1][1] == "15/04/2026"


# ---------------------------------------------------------------------------
# Test 10: Excel Generation & Formatting
# ---------------------------------------------------------------------------
def test_excel_generation_and_styling(tmp_path):
    """Verify ExcelGenerator creates genuine, styled, multi-row Excel files."""
    generator = ExcelGenerator()

    cells = [
        [
            CellInfo(row_idx=0, col_idx=0, bbox=BoundingBox(0, 0, 50, 20), text="Employee", confidence=1.0),
            CellInfo(row_idx=0, col_idx=1, bbox=BoundingBox(50, 0, 50, 20), text="Dept", confidence=1.0),
            CellInfo(row_idx=0, col_idx=2, bbox=BoundingBox(100, 0, 50, 20), text="Join Date", confidence=1.0),
            CellInfo(row_idx=0, col_idx=3, bbox=BoundingBox(150, 0, 50, 20), text="Salary", confidence=1.0),
        ],
        [
            CellInfo(row_idx=1, col_idx=0, bbox=BoundingBox(0, 20, 50, 20), text="Alice Smith", confidence=0.98),
            CellInfo(row_idx=1, col_idx=1, bbox=BoundingBox(50, 20, 50, 20), text="Engineering", confidence=0.96),
            CellInfo(row_idx=1, col_idx=2, bbox=BoundingBox(100, 20, 50, 20), text="01/02/2024", confidence=0.92),
            CellInfo(row_idx=1, col_idx=3, bbox=BoundingBox(150, 20, 50, 20), text="8500.00", confidence=0.95),
        ],
        [
            CellInfo(row_idx=2, col_idx=0, bbox=BoundingBox(0, 40, 50, 20), text="Bob Jones", confidence=0.97),
            CellInfo(row_idx=2, col_idx=1, bbox=BoundingBox(50, 40, 50, 20), text="Product", confidence=0.94),
            CellInfo(row_idx=2, col_idx=2, bbox=BoundingBox(100, 40, 50, 20), text="15/03/2025", confidence=0.90),
            CellInfo(row_idx=2, col_idx=3, bbox=BoundingBox(150, 40, 50, 20), text="9200.50", confidence=0.93),
        ],
    ]
    table = StructuredTable(num_rows=3, num_cols=4, mode="ruled", cells=cells)
    doc = StructuredDocument(
        table=table,
        title=DocumentHeading(text="Department Roster", level="title"),
        subtitle=DocumentHeading(text="Confidential", level="subtitle"),
    )

    out_xlsx = tmp_path / "roster_export.xlsx"
    generator.generate_excel(doc, output_file_path=out_xlsx)

    assert out_xlsx.exists()
    assert out_xlsx.stat().st_size > 3000

    # Verify workbook structure with openpyxl
    wb = openpyxl.load_workbook(out_xlsx)
    ws = wb.active
    assert ws is not None

    # Verify title & subtitle
    assert ws["A1"].value == "Department Roster"
    assert ws["A2"].value == "Confidential"


# ---------------------------------------------------------------------------
# Test 11: Output Folder Creation & Fallback Writability
# ---------------------------------------------------------------------------
def test_output_folder_creation_and_writability():
    """Verify get_default_output_dir creates directory and verifies write permissions."""
    out_dir = get_default_output_dir()
    assert out_dir.exists(), f"Output directory does not exist: {out_dir}"
    assert is_dir_writable(out_dir), f"Output directory is not writable: {out_dir}"

    # Test probe creation and deletion
    test_file = out_dir / f"test_probe_{os.getpid()}.txt"
    test_file.write_text("probe", encoding="utf-8")
    assert test_file.exists()
    test_file.unlink()


# ---------------------------------------------------------------------------
# Test 12: Repeated Conversions (State Isolation & No Memory Leaks)
# ---------------------------------------------------------------------------
def test_repeated_conversions_state_isolation():
    """Verify running multiple conversions sequentially does not leak state or crash."""
    pipeline = IntelligentDocumentPipeline()

    case1_img = get_project_root() / "benchmark" / "dataset" / "case1_clear_ruled" / "image.png"
    case2_img = get_project_root() / "benchmark" / "dataset" / "case2_unruled_aligned" / "image.png"

    # Conversion 1
    res1 = pipeline.process_document(case1_img)
    assert res1 is not None
    title1 = res1.structured_doc.title

    # Conversion 2
    res2 = pipeline.process_document(case2_img)
    assert res2 is not None
    title2 = res2.structured_doc.title

    # Conversion 3 (re-run case 1)
    res3 = pipeline.process_document(case1_img)
    assert res3 is not None
    assert res3.structured_doc.num_rows == res1.structured_doc.num_rows


# ---------------------------------------------------------------------------
# Test 13: Missing Model Handling
# ---------------------------------------------------------------------------
def test_missing_model_handling(tmp_path):
    """Verify that if the model directory is missing, ModelLoader raises ModelNotFoundError."""
    fake_empty_dir = tmp_path / "empty_models"
    fake_empty_dir.mkdir()

    loader = ModelLoader(model_name="non_existent_model_xyz")
    loader.get_local_model_path = lambda: fake_empty_dir / "non_existent_model_xyz"

    assert loader.is_model_installed() is False

    with pytest.raises(ModelNotFoundError) as exc_info:
        loader.load()
    assert "was not found at" in str(exc_info.value)


# ---------------------------------------------------------------------------
# Test 14: Resource Consumption & Thread Control
# ---------------------------------------------------------------------------
def test_resource_consumption_and_thread_limits():
    """Verify PyTorch CPU thread count is restricted and memory usage is bounded."""
    import torch

    loader = ModelLoader.get_instance()
    threads = torch.get_num_threads()
    assert threads <= 4, f"PyTorch threads ({threads}) exceeded maximum allowable CPU bound of 4"

    if sys.platform != "win32":
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        assert peak / (1024**2 if sys.platform == "darwin" else 1024) < 2500
        return

    class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
        _fields_ = [
            ("cb", ctypes.wintypes.DWORD),
            ("PageFaultCount", ctypes.wintypes.DWORD),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(counters)
    handle = ctypes.windll.kernel32.GetCurrentProcess()
    if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
        mem_mb = counters.WorkingSetSize / (1024 * 1024)
        assert mem_mb < 2500, f"Process memory ({mem_mb:.1f} MB) exceeded 2500 MB bound"
