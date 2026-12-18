"""Optimization and Speedup Benchmark for Phase 8G.

Executes all 4 test cases on the optimized Ink2Excel pipeline:
- Multithreaded PyTorch CPU configuration (4 threads)
- Autoregressive decoder KV-caching (use_cache=True)
- torch.inference_mode() acceleration
- Capped max_new_tokens=25
- Batched cell inference (batch_size=4)
- Context-aware correction without duplicate OCR passes

Measures:
- Per-stage latency
- OCR inference speedup factor vs baseline
- Memory consumption (physical working set MB)
- Accuracy preservation (Character accuracy, Word accuracy, Exact cell match)
"""

import os
import sys
import time
import json
import csv
import ctypes
import ctypes.wintypes
from pathlib import Path
from typing import Dict, Any, List, Tuple
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Strict offline execution
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

import torch

from ink2excel.core.preprocessing import preprocess_image, PreprocessingResult, load_image_as_rgb
from ink2excel.core.table_detection import TableDetector, TableLayout
from ink2excel.core.table_reconstruction import TableReconstructionEngine, StructuredTable
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from ink2excel.core.mixed_content import ContextualTableValidator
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


def levenshtein_distance(s1: str, s2: str) -> int:
    if len(s1) < len(s2):
        return levenshtein_distance(s2, s1)
    if len(s2) == 0:
        return len(s1)
    previous_row = range(len(s2) + 1)
    for i, c1 in enumerate(s1):
        current_row = [i + 1]
        for j, c2 in enumerate(s2):
            insertions = previous_row[j + 1] + 1
            deletions = current_row[j] + 1
            substitutions = previous_row[j] + (c1 != c2)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row
    return previous_row[-1]


def compute_accuracy(pred_table: StructuredTable, expected_csv_path: Path) -> Dict[str, float]:
    expected_rows = []
    with open(expected_csv_path, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        for row in reader:
            expected_rows.append(row)

    pred_data = pred_table.data
    total_chars = 0
    correct_chars = 0
    total_words = 0
    correct_words = 0
    total_cells = 0
    exact_cells = 0

    max_r = max(len(expected_rows), len(pred_data))
    for r in range(max_r):
        exp_row = expected_rows[r] if r < len(expected_rows) else []
        pred_row = pred_data[r] if r < len(pred_data) else []
        max_c = max(len(exp_row), len(pred_row))
        for c in range(max_c):
            exp_val = str(exp_row[c]).strip() if c < len(exp_row) else ""
            pred_val = str(pred_row[c]).strip() if c < len(pred_row) else ""

            total_cells += 1
            if exp_val == pred_val:
                exact_cells += 1

            # Char accuracy via Levenshtein
            cell_len = max(len(exp_val), len(pred_val))
            if cell_len > 0:
                dist = levenshtein_distance(exp_val, pred_val)
                matched = max(0, cell_len - dist)
                correct_chars += matched
                total_chars += cell_len
            else:
                correct_chars += 1
                total_chars += 1

            # Word accuracy
            exp_w = exp_val.split()
            pred_w = pred_val.split()
            w_len = max(len(exp_w), len(pred_w))
            if w_len > 0:
                matched_w = sum(1 for w1, w2 in zip(exp_w, pred_w) if w1 == w2)
                correct_words += matched_w
                total_words += w_len
            else:
                correct_words += 1
                total_words += 1

    return {
        "char_accuracy": round((correct_chars / max(1, total_chars)) * 100, 2),
        "word_accuracy": round((correct_words / max(1, total_words)) * 100, 2),
        "cell_accuracy": round((exact_cells / max(1, total_cells)) * 100, 2),
        "exact_matches": f"{exact_cells}/{total_cells}",
    }


def profile_case_optimized(case_id: str, engine: TableReconstructionEngine) -> Dict[str, Any]:
    case_dir = DATASET_ROOT / case_id
    img_path = case_dir / "image.png"
    expected_csv = case_dir / "expected.csv"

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
            from ink2excel.core.table_reconstruction import crop_cell_ink
            cell_crop = crop_cell_ink(raw_cell_crop := raw_crop)
        cell_crops.append((cell, cell_crop))
    timings["4_cell_segmentation_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 5: Warm Model Check
    t0 = time.perf_counter()
    engine.recognition_service._ensure_loaded()
    timings["5_model_loading_warm_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 6: Batched OCR inference
    t0 = time.perf_counter()
    matrix = [[None for _ in range(layout.num_cols)] for _ in range(layout.num_rows)]
    crops_to_infer = []
    cells_to_infer = []

    for cell, c_crop in cell_crops:
        r, c = cell.row_idx, cell.col_idx
        if r < layout.num_rows and c < layout.num_cols:
            if c_crop.size > 0 and not cell.is_empty:
                crops_to_infer.append(c_crop)
                cells_to_infer.append(cell)
            else:
                cell.is_empty = True
                cell.text = ""
                cell.confidence = 1.0
                cell.is_uncertain = False
            matrix[r][c] = cell

    if crops_to_infer:
        batch_results = engine.recognition_service.recognize_crops_batch(crops_to_infer, batch_size=4)
        for target_cell, rec_res in zip(cells_to_infer, batch_results):
            target_cell.text = rec_res.text
            target_cell.original_text = rec_res.text
            target_cell.confidence = rec_res.confidence
            target_cell.is_empty = rec_res.is_empty
            target_cell.is_uncertain = rec_res.is_uncertain
            target_cell.raw_text = rec_res.raw_text

    t_infer_total = time.perf_counter() - t0
    timings["6_ocr_inference_total_s"] = round(t_infer_total, 2)
    timings["6_ocr_inference_per_cell_s"] = round(t_infer_total / max(1, len(crops_to_infer)), 3)
    timings["cell_count"] = len(layout.cells)
    timings["non_empty_cells"] = len(crops_to_infer)

    # Stage 7 & 8: Table assembly & Context correction
    t0 = time.perf_counter()
    structured_table = StructuredTable(
        num_rows=layout.num_rows,
        num_cols=layout.num_cols,
        mode=layout.mode,
        cells=matrix,
    )
    timings["8_table_assembly_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    t0 = time.perf_counter()
    ContextualTableValidator.validate_table(structured_table)
    ContextAwareCorrectionEngine.correct_table(structured_table)
    timings["7_context_correction_ms"] = round((time.perf_counter() - t0) * 1000, 2)

    # Stage 9: Excel export generation
    t0 = time.perf_counter()
    excel_gen = ExcelGenerator()
    out_xlsx = RESULTS_ROOT / f"profile_opt_temp_{case_id}.xlsx"
    excel_gen.generate_excel(structured_table, out_xlsx)
    timings["9_excel_generation_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    if out_xlsx.exists():
        out_xlsx.unlink()

    mem_end = get_process_memory_mb()
    timings["memory_usage_mb"] = mem_end
    timings["memory_delta_mb"] = round(mem_end - mem_start, 2)

    # Accuracy metrics
    gt_json = case_dir / "ground_truth.json"
    if gt_json.exists():
        with open(gt_json, "r", encoding="utf-8") as f:
            gt_dict = json.load(f)
        from benchmark.evaluator import evaluate_table_result
        eval_res = evaluate_table_result(structured_table, gt_dict, t_infer_total)
        timings["accuracy"] = {
            "char_accuracy": round(eval_res.mean_char_accuracy * 100, 2),
            "word_accuracy": round(eval_res.mean_word_accuracy * 100, 2),
            "cell_accuracy": round(eval_res.exact_match_ratio * 100, 2),
            "exact_matches": f"{eval_res.exact_cell_matches}/{eval_res.total_expected_cells}",
        }

    return timings


def run_benchmark():
    print("=" * 80)
    print("PHASE 8G: OPTIMIZED OCR PERFORMANCE & SPEED BENCHMARK")
    print("=" * 80)

    # Load baseline results
    baseline_file = RESULTS_ROOT / "stage_profiling_baseline.json"
    baseline_data = {}
    if baseline_file.exists():
        with open(baseline_file, "r", encoding="utf-8") as f:
            baseline_data = json.load(f)

    # Initialize warm model
    print("\nWarming up singleton model...")
    t0 = time.perf_counter()
    loader = ModelLoader.get_instance()
    rec_service = HandwritingRecognitionService(model_loader=loader)
    rec_service._ensure_loaded()
    engine = TableReconstructionEngine(recognition_service=rec_service)
    warm_up_s = round(time.perf_counter() - t0, 2)
    print(f"Warm model ready in: {warm_up_s}s on device: {loader.device}")
    print(f"Configured PyTorch CPU threads: {torch.get_num_threads()}")

    test_cases = [
        "case1_clear_ruled",
        "case2_unruled_aligned",
        "case3_financial_records",
        "case4_difficult_handwriting",
    ]

    opt_results = {
        "cases": {},
        "comparison": {},
    }

    total_base_infer_s = 0.0
    total_opt_infer_s = 0.0

    for case_id in test_cases:
        print(f"\n" + "-" * 70)
        print(f"BENCHMARKING: {case_id}")
        print("-" * 70)
        timings = profile_case_optimized(case_id, engine)
        opt_results["cases"][case_id] = timings

        base_case = baseline_data.get("cases", {}).get(case_id, {})
        base_infer = base_case.get("6_ocr_inference_total_s", 0.0)
        opt_infer = timings["6_ocr_inference_total_s"]
        total_base_infer_s += base_infer
        total_opt_infer_s += opt_infer

        speedup = round(base_infer / max(0.01, opt_infer), 2)
        timings["speedup_factor"] = speedup

        print(f"  Stage 1 (Image Loading)      : {timings['1_image_loading_ms']} ms")
        print(f"  Stage 2 (Preprocessing)      : {timings['2_preprocessing_ms']} ms")
        print(f"  Stage 3 (Table Detection)    : {timings['3_table_detection_ms']} ms")
        print(f"  Stage 4 (Cell Segmentation)  : {timings['4_cell_segmentation_ms']} ms")
        print(f"  Stage 6 (OCR Inference Total): {opt_infer}s ({timings['non_empty_cells']} cells @ {timings['6_ocr_inference_per_cell_s']} s/cell)")
        print(f"    -> Baseline Inference Time : {base_infer}s")
        print(f"    -> Latency Reduction       : {round(base_infer - opt_infer, 1)}s faster")
        print(f"    -> Speedup Factor          : {speedup}x")
        print(f"  Stage 7 (Context Correction) : {timings['7_context_correction_ms']} ms")
        print(f"  Stage 9 (Excel Generation)   : {timings['9_excel_generation_ms']} ms")
        print(f"  RAM Working Set              : {timings['memory_usage_mb']} MB")
        if "accuracy" in timings:
            acc = timings["accuracy"]
            print(f"  Accuracy: Char {acc['char_accuracy']}%, Word {acc['word_accuracy']}%, Cell {acc['cell_accuracy']}% ({acc['exact_matches']})")

    overall_speedup = round(total_base_infer_s / max(0.01, total_opt_infer_s), 2)
    opt_results["overall"] = {
        "baseline_total_inference_s": round(total_base_infer_s, 2),
        "optimized_total_inference_s": round(total_opt_infer_s, 2),
        "total_seconds_saved": round(total_base_infer_s - total_opt_infer_s, 2),
        "overall_speedup_factor": overall_speedup,
    }

    out_file = RESULTS_ROOT / "stage_profiling_optimized.json"
    with open(out_file, "w", encoding="utf-8") as f:
        json.dump(opt_results, f, indent=2)

    print("\n" + "=" * 80)
    print("FINAL PHASE 8G OPTIMIZATION SUMMARY")
    print("=" * 80)
    print(f"Baseline Total OCR Inference : {round(total_base_infer_s, 1)}s")
    print(f"Optimized Total OCR Inference: {round(total_opt_infer_s, 1)}s")
    print(f"Total Processing Time Saved  : {round(total_base_infer_s - total_opt_infer_s, 1)}s")
    print(f"Overall Speedup Factor       : {overall_speedup}x")
    print(f"Results saved to: {out_file}")
    print("=" * 80)


if __name__ == "__main__":
    run_benchmark()
