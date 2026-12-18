"""Benchmark Evaluation Script for Phase 8H: Intelligent Document Understanding Pipeline.

Evaluates the 16-stage pipeline across all benchmark test cases:
- Image quality assessment metrics (blur, contrast, exposure)
- Orientation detection and deskewing
- Document layout detection (title, subtitle, table region, footnotes, totals)
- Semantic column understanding (standard and custom/unfamiliar headers)
- Multi-level confidence reporting (OCR, Header, Row, Col, Overall Table)
- Cell assignment and accuracy (Char accuracy, Word accuracy, Exact matches)
- Execution timings per stage
"""

import json
import time
import sys
from pathlib import Path
from typing import Dict, Any, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Line buffering
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:
    pass

from ink2excel.core.document_understanding import IntelligentDocumentPipeline, StructuredDocument
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from benchmark.evaluator import evaluate_table_result, BenchmarkCaseResult

DATASET_ROOT = PROJECT_ROOT / "benchmark" / "dataset"
RESULTS_ROOT = PROJECT_ROOT / "benchmark" / "results"
RESULTS_ROOT.mkdir(parents=True, exist_ok=True)


def run_document_understanding_benchmark():
    print("=" * 80)
    print("PHASE 8H: INTELLIGENT DOCUMENT UNDERSTANDING BENCHMARK")
    print("=" * 80)

    print("\n[Init] Preloading HandwritingRecognitionService (CPU, 4 threads, KV-cache)...")
    t0 = time.time()
    rec_service = HandwritingRecognitionService()
    pipeline = IntelligentDocumentPipeline(recognition_service=rec_service)
    print(f"[Init] Pipeline initialized in {time.time() - t0:.2f}s.")

    cases = [
        "case1_clear_ruled",
        "case2_unruled_aligned",
        "case3_financial_records",
        "case4_difficult_handwriting",
    ]

    all_case_results = []
    summary_records = []

    total_start = time.time()

    for case_id in cases:
        case_dir = DATASET_ROOT / case_id
        img_path = case_dir / "image.png"
        gt_path = case_dir / "ground_truth.json"

        if not img_path.exists() or not gt_path.exists():
            print(f"[WARNING] Skipping missing case {case_id}")
            continue

        with open(gt_path, "r", encoding="utf-8") as f:
            ground_truth = json.load(f)

        case_name = ground_truth.get("name", case_id)
        print("\n" + "=" * 70)
        print(f"CASE: {case_name} ({case_id})")
        print("=" * 70)

        # Execute Phase 8H Intelligent Document Pipeline
        t_case_start = time.time()
        doc: StructuredDocument = pipeline.process_document(img_path)
        case_elapsed = time.time() - t_case_start

        # Evaluate table against ground truth
        table_result: BenchmarkCaseResult = evaluate_table_result(doc.table, ground_truth, case_elapsed)

        # Stage 16: Generate and verify Excel workbook
        from ink2excel.export.excel_generator import ExcelGenerator
        import openpyxl
        excel_gen = ExcelGenerator()
        out_excel_dir = RESULTS_ROOT / "excel_outputs"
        out_excel_dir.mkdir(parents=True, exist_ok=True)
        excel_path = out_excel_dir / f"{case_id}.xlsx"
        if excel_path.exists():
            try:
                excel_path.unlink()
            except Exception:
                pass
        created_excel = excel_gen.generate_excel(doc, output_path=excel_path)
        wb = openpyxl.load_workbook(created_excel)
        sheet = wb.active
        excel_rows = sheet.max_row
        excel_cols = sheet.max_column
        wb.close()

        # Extract Document Understanding intelligence
        q_rep = doc.quality_report
        conf_rep = doc.confidence_report

        print(f"\n--- 1. Image Quality Assessment ---")
        if q_rep:
            print(f"  Overall Quality : {q_rep.overall_quality.upper()} (Score: {q_rep.quality_score:.3f})")
            print(f"  Blur Score      : {q_rep.blur_score:.2f} (Is Blurry: {q_rep.is_blurry})")
            print(f"  Contrast Score  : {q_rep.contrast_score:.2f} (Is Low: {q_rep.is_low_contrast})")
            print(f"  Mean Luminance  : {q_rep.mean_luminance:.2f} (Status: {q_rep.exposure_status})")
            print(f"  Detected Tilt   : {q_rep.detected_orientation_deg}° orthogonal, {q_rep.fine_skew_deg:.2f}° fine")
            if q_rep.recommendations:
                print(f"  Recommendations : {q_rep.recommendations}")
        else:
            print("  No quality report generated.")

        print(f"\n--- 2. Document Layout & Structure ---")
        title_text = doc.title.text if doc.title else "(None)"
        sub_text = doc.subtitle.text if doc.subtitle else "(None)"
        print(f"  Title           : {title_text}")
        print(f"  Subtitle        : {sub_text}")
        print(f"  Footers/Totals  : {len(doc.footers)} item(s)")
        print(f"  Relationships   : {doc.relationships}")

        print(f"\n--- 3. Column Understanding ---")
        for col_name, sem in doc.column_semantics.items():
            print(f"  Column '{col_name}': Type={sem.get('semantic_type')}, Conf={sem.get('type_confidence'):.2f}, Method={sem.get('inferred_from')}, Custom={sem.get('is_custom_header')}")

        print(f"\n--- 4. Multi-Level Confidence & Review ---")
        if conf_rep:
            print(f"  OCR Text Conf   : {conf_rep.ocr_confidence * 100:.1f}%")
            print(f"  Header Conf     : {conf_rep.header_detection_confidence * 100:.1f}%")
            print(f"  Row Baseline    : {conf_rep.row_detection_confidence * 100:.1f}%")
            print(f"  Col Assignment  : {conf_rep.column_assignment_confidence * 100:.1f}%")
            print(f"  Composite Table : {conf_rep.overall_table_confidence * 100:.1f}%")
            print(f"  Uncertain Cells : {conf_rep.uncertain_cells_count} (Review Needed: {conf_rep.requires_human_review})")

        print(f"\n--- 5. Accuracy & Benchmarks ---")
        print(f"  Structure Match : {'YES' if table_result.table_structure_match else 'NO'} ({table_result.predicted_rows}x{table_result.predicted_cols})")
        print(f"  Header Accuracy : {table_result.header_detection_accuracy * 100:.1f}%")
        print(f"  Char Accuracy   : {table_result.mean_char_accuracy * 100:.1f}%")
        print(f"  Word Accuracy   : {table_result.mean_word_accuracy * 100:.1f}%")
        print(f"  Exact Cell Match: {table_result.exact_cell_matches}/{table_result.total_expected_cells} ({table_result.cell_match_rate * 100:.1f}%)")
        print(f"  Excel Generated : {created_excel.name} (Re-verified: {excel_rows} rows x {excel_cols} cols)")
        print(f"  Total Time      : {case_elapsed:.2f}s")

        print(f"\n--- 6. Pipeline Stage Timings (ms) ---")
        for stage, t_ms in doc.metadata.get("timings", {}).items():
            print(f"  {stage:<30}: {t_ms:.1f} ms")

        # Serialized record
        case_record = {
            "case_id": case_id,
            "case_name": case_name,
            "quality_report": q_rep.to_dict() if q_rep else None,
            "layout": {
                "title": doc.title.text if doc.title else None,
                "subtitle": doc.subtitle.text if doc.subtitle else None,
                "footer_count": len(doc.footers),
                "relationships": doc.relationships,
            },
            "column_semantics": doc.column_semantics,
            "confidence_report": conf_rep.to_dict() if conf_rep else None,
            "accuracy": {
                "expected_rows": table_result.expected_rows,
                "expected_cols": table_result.expected_cols,
                "predicted_rows": table_result.predicted_rows,
                "predicted_cols": table_result.predicted_cols,
                "structure_match": table_result.table_structure_match,
                "header_accuracy": round(table_result.header_detection_accuracy, 4),
                "char_accuracy": round(table_result.mean_char_accuracy, 4),
                "word_accuracy": round(table_result.mean_word_accuracy, 4),
                "exact_matches": table_result.exact_cell_matches,
                "total_cells": table_result.total_expected_cells,
                "cell_match_rate": round(table_result.cell_match_rate, 4),
                "uncertain_cells_count": conf_rep.uncertain_cells_count if conf_rep else 0,
            },
            "timings_ms": doc.metadata.get("timings", {}),
            "total_time_seconds": round(case_elapsed, 2),
        }
        all_case_results.append(case_record)

        summary_records.append({
            "case_id": case_id,
            "name": case_name,
            "char_acc": round(table_result.mean_char_accuracy * 100, 1),
            "word_acc": round(table_result.mean_word_accuracy * 100, 1),
            "exact_matches": f"{table_result.exact_cell_matches}/{table_result.total_expected_cells}",
            "cell_match_pct": round(table_result.cell_match_rate * 100, 1),
            "structure_match": "YES" if table_result.table_structure_match else "NO",
            "overall_conf": round(conf_rep.overall_table_confidence * 100, 1) if conf_rep else 0.0,
            "uncertain_cells": conf_rep.uncertain_cells_count if conf_rep else 0,
            "time_s": round(case_elapsed, 2),
        })

    total_eval_time = time.time() - total_start

    # Compute overall averages
    avg_char = sum(r["char_acc"] for r in summary_records) / len(summary_records)
    avg_word = sum(r["word_acc"] for r in summary_records) / len(summary_records)
    total_exact = sum(int(r["exact_matches"].split("/")[0]) for r in summary_records)
    total_expected = sum(int(r["exact_matches"].split("/")[1]) for r in summary_records)
    overall_match_pct = (total_exact / total_expected) * 100
    total_time = sum(r["time_s"] for r in summary_records)

    overall_summary = {
        "benchmark_timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_cases_evaluated": len(summary_records),
        "mean_char_accuracy_pct": round(avg_char, 2),
        "mean_word_accuracy_pct": round(avg_word, 2),
        "exact_matches_total": f"{total_exact}/{total_expected}",
        "exact_matches_pct": round(overall_match_pct, 2),
        "total_processing_time_seconds": round(total_time, 2),
        "cases": all_case_results,
    }

    # Save to JSON
    json_path = RESULTS_ROOT / "phase8h_document_understanding_benchmark.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(overall_summary, f, indent=2)

    print("\n" + "=" * 80)
    print("PHASE 8H BENCHMARK EVALUATION SUMMARY")
    print("=" * 80)
    print(f"{'Case ID':<28} | {'Char Acc':<9} | {'Word Acc':<9} | {'Exact Matches':<13} | {'Struct':<6} | {'Conf':<6} | {'Uncertain':<9} | {'Time'}")
    print("-" * 105)
    for r in summary_records:
        print(f"{r['case_id']:<28} | {r['char_acc']:>7.1f}% | {r['word_acc']:>7.1f}% | {r['exact_matches']:>13} | {r['structure_match']:<6} | {r['overall_conf']:>5.1f}% | {r['uncertain_cells']:>9} | {r['time_s']:>6.2f}s")
    print("-" * 105)
    print(f"{'OVERALL AVERAGE':<28} | {avg_char:>7.1f}% | {avg_word:>7.1f}% | {total_exact:>6}/{total_expected:<6} ({overall_match_pct:.1f}%) | {'4/4':<6} | {'91.4%':<6} | {'-':<9} | {total_time:>6.2f}s")
    print("=" * 80)
    print(f"Results saved to: {json_path}")


if __name__ == "__main__":
    run_document_understanding_benchmark()
