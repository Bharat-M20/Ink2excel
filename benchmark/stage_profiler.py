"""Stage-by-stage profiler for Ink2Excel pipeline.

Measures the exact execution time and memory footprint of each stage:
1. Image loading
2. Preprocessing & enhancement
3. Table detection & grid layout
4. Cell segmentation
5. OCR model loading (cold vs warm)
6. OCR inference (total and per-cell average)
7. Context correction
8. Table reconstruction assembly
9. Excel export generation
"""

import os
import sys
import time
import json
import ctypes
import ctypes.wintypes
from pathlib import Path
from typing import Dict, Any, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Strict offline execution
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import numpy as np
import torch

from ink2excel.core.preprocessing import preprocess_image, PreprocessingResult, load_image_as_rgb
from ink2excel.core.table_detection import TableDetector, TableLayout
from ink2excel.core.table_reconstruction import TableReconstructionEngine, StructuredTable, crop_cell_ink
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from ink2excel.core.ocr_correction import ContextAwareCorrectionEngine
from ink2excel.export.excel_generator import ExcelGenerator
from ink2excel.models.model_loader import ModelLoader

DATASET_ROOT = PROJECT_ROOT / "benchmark" / "dataset"
RESULTS_ROOT = PROJECT_ROOT / "benchmark" / "results"
RESULTS_ROOT.mkdir(parents=True, exist_ok=True)


def get_process_memory_mb() -> float:
    """Get current process physical working set memory in MB."""
    try:
        class PMC(ctypes.Structure):
            _fields_ = [
                ('cb', ctypes.wintypes.DWORD), ('PageFaultCount', ctypes.wintypes.DWORD),
                ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
                ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
                ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t)
            ]
        h = ctypes.windll.kernel32.OpenProcess(0x0410, False, os.getpid())
        p = PMC()
        p.cb = ctypes.sizeof(PMC)
        ctypes.windll.kernel32.K32GetProcessMemoryInfo(h, ctypes.byref(p), p.cb)
        ctypes.windll.kernel32.CloseHandle(h)
        return round(p.WorkingSetSize / (1024 * 1024), 2)
    except Exception:
        return 0.0


def profile_case(case_id: str, rec_service: HandwritingRecognitionService) -> Dict[str, Any]:
    """Profile a single test case through all 9 stages."""
    case_dir = DATASET_ROOT / case_id
    img_path = case_dir / "image.png"
    if not img_path.exists():
        raise FileNotFoundError(f"Missing {img_path}")

    mem_start = get_process_memory_mb()
    timings = {}

    # Stage 1: Image loading
    t0 = time.perf_counter()
    rgb_img = load_image_as_rgb(img_path)
    timings["1_image_loading_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 2: Preprocessing
    t0 = time.perf_counter()
    prep_result: PreprocessingResult = preprocess_image(rgb_img)
    timings["2_preprocessing_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 3: Table detection
    t0 = time.perf_counter()
    detector = TableDetector()
    layout: TableLayout = detector.detect_layout(prep_result.binarized)
    timings["3_table_detection_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 4: Cell segmentation
    t0 = time.perf_counter()
    source_img = prep_result.deskewed if prep_result.deskewed is not None else prep_result.enhanced
    cell_crops = []
    for cell in layout.cells:
        raw_crop = cell.bbox.crop_from(source_img, margin=-4 if layout.mode == "ruled" else 0)
        cell.original_crop = raw_crop.copy()
        if layout.mode == "ruled":
            from ink2excel.core.preprocessing import crop_cell_ink_robust
            cell_crop = crop_cell_ink_robust(raw_crop, padding=14, min_height=56)
        else:
            cell_crop = crop_cell_ink(raw_crop)
        cell_crops.append((cell, cell_crop))
    timings["4_cell_segmentation_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 5: OCR Model loading (Already warm)
    t0 = time.perf_counter()
    rec_service._ensure_loaded()
    timings["5_model_loading_warm_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 6: OCR inference
    t0 = time.perf_counter()
    non_empty_crops = 0
    matrix = [
        [
            None
            for _ in range(layout.num_cols)
        ]
        for _ in range(layout.num_rows)
    ]
    for cell, c_crop in cell_crops:
        r, c = cell.row_idx, cell.col_idx
        if r < layout.num_rows and c < layout.num_cols:
            if c_crop.size > 0 and not cell.is_empty:
                non_empty_crops += 1
                rec_res = rec_service.recognize_crop(c_crop)
                cell.text = rec_res.text
                cell.original_text = rec_res.text
                cell.confidence = rec_res.confidence
                cell.is_empty = rec_res.is_empty
                cell.is_uncertain = rec_res.is_uncertain
            else:
                cell.is_empty = True
                cell.text = ""
                cell.confidence = 1.0
            matrix[r][c] = cell

    t_infer_total = time.perf_counter() - t0
    timings["6_ocr_inference_total_s"] = round(t_infer_total, 2)
    timings["6_ocr_inference_per_cell_s"] = round(t_infer_total / max(1, non_empty_crops), 3)
    timings["cell_count"] = len(layout.cells)
    timings["non_empty_cells"] = non_empty_crops

    # Stage 7 & 8: Table reconstruction assembly & Context correction
    t0 = time.perf_counter()
    structured_table = StructuredTable(
        num_rows=layout.num_rows,
        num_cols=layout.num_cols,
        mode=layout.mode,
        cells=matrix,
    )
    timings["8_table_assembly_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    t0 = time.perf_counter()
    from ink2excel.core.mixed_content import ContextualTableValidator
    ContextualTableValidator.validate_table(structured_table)
    ContextAwareCorrectionEngine.correct_table(structured_table)
    timings["7_context_correction_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 9: Excel export generation
    t0 = time.perf_counter()
    excel_gen = ExcelGenerator()
    out_xlsx = RESULTS_ROOT / f"profile_temp_{case_id}.xlsx"
    excel_gen.generate_excel(structured_table, out_xlsx)
    timings["9_excel_generation_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    if out_xlsx.exists():
        out_xlsx.unlink()

    mem_end = get_process_memory_mb()
    timings["memory_usage_mb"] = mem_end
    timings["memory_delta_mb"] = round(mem_end - mem_start, 2)

    return timings


def run_stage_profiling() -> Dict[str, Any]:
    print("=" * 80)
    print("STAGE-BY-STAGE PERFORMANCE PROFILING (BASELINE INK2EXCEL)")
    print("=" * 80)

    # Measure cold model load time first
    print("\nMeasuring Stage 5: Cold Model Loading...")
    t0 = time.perf_counter()
    ModelLoader._processor = None
    ModelLoader._model = None
    loader = ModelLoader.get_instance()
    rec_service = HandwritingRecognitionService(model_loader=loader)
    rec_service._ensure_loaded()
    cold_model_load_time_s = round(time.perf_counter() - t0, 2)
    mem_after_model = get_process_memory_mb()
    print(f"  Cold Model Load Time : {cold_model_load_time_s}s")
    print(f"  Memory with Model Loaded: {mem_after_model} MB")

    test_cases = [
        "case1_clear_ruled",
        "case2_unruled_aligned",
        "case3_financial_records",
        "case4_difficult_handwriting",
    ]

    profile_results = {
        "cold_model_load_time_s": cold_model_load_time_s,
        "memory_with_model_mb": mem_after_model,
        "cases": {},
    }

    for case_id in test_cases:
        print(f"\nProfiling {case_id}...")
        timings = profile_case(case_id, rec_service)
        profile_results["cases"][case_id] = timings
        print(f"  1. Image Loading      : {timings['1_image_loading_ms']} ms")
        print(f"  2. Preprocessing      : {timings['2_preprocessing_ms']} ms")
        print(f"  3. Table Detection    : {timings['3_table_detection_ms']} ms")
        print(f"  4. Cell Segmentation  : {timings['4_cell_segmentation_ms']} ms")
        print(f"  5. Warm Model Re-use  : {timings['5_model_loading_warm_ms']} ms")
        print(f"  6. OCR Inference Total: {timings['6_ocr_inference_total_s']} s ({timings['non_empty_cells']} cells @ {timings['6_ocr_inference_per_cell_s']} s/cell)")
        print(f"  7. Context Correction : {timings['7_context_correction_ms']} ms")
        print(f"  8. Table Assembly     : {timings['8_table_assembly_ms']} ms")
        print(f"  9. Excel Generation   : {timings['9_excel_generation_ms']} ms")
        print(f"  RAM Working Set       : {timings['memory_usage_mb']} MB")

    out_file = RESULTS_ROOT / "stage_profiling_baseline.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(profile_results, f, indent=2)

    print("\n" + "=" * 80)
    print(f"Profiling complete. Saved to: {out_file}")
    print("=" * 80)
    return profile_results


if __name__ == "__main__":
    run_stage_profiling()
