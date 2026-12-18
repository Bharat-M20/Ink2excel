"""Benchmark Runner for Ink2Excel.

Executes the pipeline on all benchmark test cases, computes comprehensive
metrics, stores results in JSON and CSV, and prints a detailed breakdown.
"""

import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import List, Dict, Any, Tuple
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Line buffering for clear progress in logs/terminal
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

from ink2excel.core.preprocessing import preprocess_image
from ink2excel.core.table_detection import TableDetector
from ink2excel.core.table_reconstruction import TableReconstructionEngine, StructuredTable
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from benchmark.evaluator import evaluate_table_result, BenchmarkCaseResult, CellEvaluation

DATASET_ROOT = PROJECT_ROOT / "benchmark" / "dataset"
RESULTS_ROOT = PROJECT_ROOT / "benchmark" / "results"


class BenchmarkRunner:
    """Orchestrates repeatable execution and evaluation of benchmark cases."""

    def __init__(self, dataset_dir: Path = DATASET_ROOT, results_dir: Path = RESULTS_ROOT) -> None:
        self.dataset_dir = dataset_dir
        self.results_dir = results_dir
        self.results_dir.mkdir(parents=True, exist_ok=True)

        print("[BenchmarkRunner] Initializing handwriting recognition model (CPU)...")
        t0 = time.time()
        self.recognition_service = HandwritingRecognitionService()
        self.engine = TableReconstructionEngine(recognition_service=self.recognition_service)
        init_time = time.time() - t0
        print(f"[BenchmarkRunner] Model initialized in {init_time:.2f}s.")

    def run_case(self, case_dir: Path) -> BenchmarkCaseResult:
        """Execute the pipeline on a single benchmark case directory."""
        img_path = case_dir / "image.png"
        gt_path = case_dir / "ground_truth.json"

        if not img_path.exists() or not gt_path.exists():
            raise FileNotFoundError(f"Missing image.png or ground_truth.json in: {case_dir}")

        with open(gt_path, "r", encoding="utf-8") as f:
            ground_truth = json.load(f)

        case_id = ground_truth.get("id", case_dir.name)
        case_name = ground_truth.get("name", case_id)

        print(f"\n" + "-" * 75)
        print(f"RUNNING BENCHMARK CASE: {case_name} ({case_id})")
        print("-" * 75)

        t_start = time.time()
        prep_result = preprocess_image(img_path)
        table = self.engine.reconstruct_table(prep_result)
        elapsed = time.time() - t_start

        # Evaluate against ground truth
        result = evaluate_table_result(table, ground_truth, elapsed)

        print(f"Time Taken            : {result.total_time_seconds:.2f}s")
        print(f"Mode (Expected/Got)   : {result.expected_mode.upper()} / {result.predicted_mode.upper()} ({'MATCH' if result.mode_match else 'MISMATCH'})")
        print(f"Layout (Rows x Cols)  : {result.expected_rows}x{result.expected_cols} (Expected) vs {result.predicted_rows}x{result.predicted_cols} (Got)")
        print(f"Structure Match       : {'YES' if result.table_structure_match else 'NO'}")
        print(f"Header Accuracy       : {result.header_detection_accuracy * 100.0:.1f}%")
        print(f"Character Accuracy    : {result.mean_char_accuracy * 100.0:.1f}%")
        print(f"Word Accuracy         : {result.mean_word_accuracy * 100.0:.1f}%")
        print(f"Exact Cell Match Rate : {result.exact_cell_matches}/{result.total_expected_cells} ({result.cell_match_rate * 100.0:.1f}%)")
        print(f"Mean Cell Confidence  : {result.mean_confidence:.3f}")
        print(f"Uncertain Cells       : {result.uncertain_cells_count} (Precision: {result.uncertainty_precision * 100.0:.1f}%, Recall: {result.uncertainty_recall * 100.0:.1f}%)")

        print("\nPredicted Table Markdown:")
        print(table.to_markdown())

        if result.failed_cells:
            print(f"\nDiscrepancies / Incorrect Cells ({len(result.failed_cells)}):")
            for fc in result.failed_cells:
                unc_flag = " [UNCERTAIN FLAG (?)]" if fc.is_uncertain else ""
                print(f"  - Cell [{fc.row},{fc.col}]: Expected='{fc.expected_text}' | Got='{fc.predicted_text}' (Char Acc: {fc.char_accuracy * 100.0:.0f}%, Conf: {fc.confidence:.2f}){unc_flag}")
        else:
            print("\nAll cells matched ground truth perfectly!")

        return result

    def run_all(self) -> Tuple[List[BenchmarkCaseResult], Dict[str, Any]]:
        """Run all test cases in the dataset directory and generate reports."""
        case_dirs = sorted([d for d in self.dataset_dir.iterdir() if d.is_dir()])
        if not case_dirs:
            raise FileNotFoundError(f"No benchmark case directories found in {self.dataset_dir}")

        case_results: List[BenchmarkCaseResult] = []
        total_start = time.time()

        for c_dir in case_dirs:
            res = self.run_case(c_dir)
            case_results.append(res)

        total_elapsed = time.time() - total_start

        # Aggregate metrics
        num_cases = len(case_results)
        struct_matches = sum(1 for r in case_results if r.table_structure_match)
        total_exp_cells = sum(r.total_expected_cells for r in case_results)
        total_exact_matches = sum(r.exact_cell_matches for r in case_results)

        mean_char_acc = float(np.mean([r.mean_char_accuracy for r in case_results]))
        mean_word_acc = float(np.mean([r.mean_word_accuracy for r in case_results]))
        mean_header_acc = float(np.mean([r.header_detection_accuracy for r in case_results]))
        mean_row_acc = float(np.mean([r.row_detection_accuracy for r in case_results]))
        mean_col_acc = float(np.mean([r.col_detection_accuracy for r in case_results]))
        mean_cell_assign = float(np.mean([r.cell_assignment_accuracy for r in case_results]))
        overall_cell_match = (total_exact_matches / float(max(1, total_exp_cells)))

        total_uncertain = sum(r.uncertain_cells_count for r in case_results)
        mean_confidence = float(np.mean([r.mean_confidence for r in case_results]))

        summary: Dict[str, Any] = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "total_cases": num_cases,
            "structure_accuracy": struct_matches / float(max(1, num_cases)),
            "structure_matches": f"{struct_matches}/{num_cases}",
            "row_detection_accuracy": mean_row_acc,
            "col_detection_accuracy": mean_col_acc,
            "header_detection_accuracy": mean_header_acc,
            "cell_assignment_accuracy": mean_cell_assign,
            "mean_char_accuracy": mean_char_acc,
            "mean_word_accuracy": mean_word_acc,
            "exact_cell_match_rate": overall_cell_match,
            "exact_cell_matches": f"{total_exact_matches}/{total_exp_cells}",
            "mean_confidence": mean_confidence,
            "total_uncertain_cells": total_uncertain,
            "total_time_seconds": total_elapsed,
        }

        # Save JSON Report
        json_report_path = self.results_dir / "baseline_results.json"
        full_report = {
            "summary": summary,
            "cases": [r.to_dict() for r in case_results],
        }
        with open(json_report_path, "w", encoding="utf-8") as f:
            json.dump(full_report, f, indent=2)

        # Save CSV Summary
        csv_report_path = self.results_dir / "baseline_summary.csv"
        self._write_csv_summary(case_results, summary, csv_report_path)

        # Print Final Summary Table
        self._print_final_summary(case_results, summary, json_report_path, csv_report_path)

        return case_results, summary

    def _write_csv_summary(
        self,
        cases: List[BenchmarkCaseResult],
        summary: Dict[str, Any],
        csv_path: Path,
    ) -> None:
        """Write tabular summary to CSV."""
        headers = [
            "Case ID",
            "Name",
            "Mode",
            "Expected Shape",
            "Got Shape",
            "Structure Match",
            "Header Acc (%)",
            "Char Acc (%)",
            "Word Acc (%)",
            "Exact Matches",
            "Cell Match Rate (%)",
            "Mean Confidence",
            "Uncertain Cells",
            "Time (s)",
        ]

        rows = []
        for c in cases:
            rows.append([
                c.case_id,
                c.name,
                c.predicted_mode,
                f"{c.expected_rows}x{c.expected_cols}",
                f"{c.predicted_rows}x{c.predicted_cols}",
                "YES" if c.table_structure_match else "NO",
                f"{c.header_detection_accuracy * 100.0:.1f}",
                f"{c.mean_char_accuracy * 100.0:.1f}",
                f"{c.mean_word_accuracy * 100.0:.1f}",
                f"{c.exact_cell_matches}/{c.total_expected_cells}",
                f"{c.cell_match_rate * 100.0:.1f}",
                f"{c.mean_confidence:.3f}",
                c.uncertain_cells_count,
                f"{c.total_time_seconds:.2f}",
            ])

        # Overall average row
        rows.append([
            "OVERALL / BASELINE",
            "All Cases Average",
            "-",
            "-",
            "-",
            summary["structure_matches"],
            f"{summary['header_detection_accuracy'] * 100.0:.1f}",
            f"{summary['mean_char_accuracy'] * 100.0:.1f}",
            f"{summary['mean_word_accuracy'] * 100.0:.1f}",
            summary["exact_cell_matches"],
            f"{summary['exact_cell_match_rate'] * 100.0:.1f}",
            f"{summary['mean_confidence']:.3f}",
            summary["total_uncertain_cells"],
            f"{summary['total_time_seconds']:.2f}",
        ])

        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            writer.writerows(rows)

    def _print_final_summary(
        self,
        cases: List[BenchmarkCaseResult],
        summary: Dict[str, Any],
        json_path: Path,
        csv_path: Path,
    ) -> None:
        """Display clean executive summary in terminal."""
        print("\n" + "=" * 80)
        print("INK2EXCEL PHASE 8A: OCR & TABLE ACCURACY BENCHMARK BASELINE")
        print("=" * 80)
        print(f"Total Test Cases Evaluated : {summary['total_cases']}")
        print(f"Table Structure Accuracy   : {summary['structure_matches']} ({summary['structure_accuracy'] * 100.0:.1f}%)")
        print(f"Row Detection Accuracy     : {summary['row_detection_accuracy'] * 100.0:.1f}%")
        print(f"Column Detection Accuracy  : {summary['col_detection_accuracy'] * 100.0:.1f}%")
        print(f"Header Recognition Accuracy: {summary['header_detection_accuracy'] * 100.0:.1f}%")
        print(f"Cell Assignment Accuracy   : {summary['cell_assignment_accuracy'] * 100.0:.1f}%")
        print(f"Character Accuracy (CER)   : {summary['mean_char_accuracy'] * 100.0:.1f}%")
        print(f"Word Accuracy (WER)        : {summary['mean_word_accuracy'] * 100.0:.1f}%")
        print(f"Exact Cell Match Rate      : {summary['exact_cell_matches']} ({summary['exact_cell_match_rate'] * 100.0:.1f}%)")
        print(f"Mean Confidence Score      : {summary['mean_confidence']:.3f}")
        print(f"Uncertain Flagged Cells    : {summary['total_uncertain_cells']}")
        print(f"Total Processing Time      : {summary['total_time_seconds']:.2f}s")
        print("-" * 80)
        print(f"Full JSON Report Saved     : {json_path}")
        print(f"CSV Summary Report Saved   : {csv_path}")
        print("=" * 80)


def main():
    runner = BenchmarkRunner()
    runner.run_all()


if __name__ == "__main__":
    main()
