"""Exercise the bundled recognizer and the actual spreadsheet saved after review."""
from pathlib import Path
import json
import numpy as np
import openpyxl

from ink2excel.app import create_application
from ink2excel.core.document_understanding import IntelligentDocumentPipeline
from ink2excel.core.document_layout import StructuredDocument
from ink2excel.core.table_detection import BoundingBox, CellInfo
from ink2excel.core.table_reconstruction import StructuredTable
from ink2excel.export.excel_generator import ExcelGenerator
from ink2excel.ui.review_widget import ReviewWidget


def test_bundled_model_and_excel_roundtrip(tmp_path):
    root = Path(__file__).resolve().parents[1] / "benchmark" / "dataset"
    pipeline = IntelligentDocumentPipeline()
    exact = 0
    count = 0
    for directory in sorted(root.glob("case*")):
        expected = json.loads((directory/"ground_truth.json").read_text(encoding="utf-8"))["grid"]
        result = pipeline.process(directory/"image.png")
        path = ExcelGenerator(tmp_path).generate_excel(result.structured_doc, base_name=directory.name)
        ws = openpyxl.load_workbook(path).active
        assert (ws.max_row, ws.max_column) == (len(expected), len(expected[0]))
        for row, answers in zip(ws.rows, expected):
            for cell, answer in zip(row, answers):
                value = cell.value
                if cell.data_type == "n" and value is not None:
                    if "." in answer:
                        assert "$" not in cell.number_format
                        value = f"{value:.2f}"
                    else:
                        value = str(value)
                exact += value == answer
                count += 1
    assert count == 73
    assert exact >= 70


def test_reviewing_an_empty_cell_preserves_literal_edits(tmp_path):
    app = create_application()
    cells = [[CellInfo(0, col, BoundingBox(0, 0, 60, 25), is_empty=True) for col in range(3)]]
    doc = StructuredDocument(table=StructuredTable(1, 3, "ruled", cells))
    review = ReviewWidget()
    review.set_table(doc)
    saved = []
    review.save_requested.connect(saved.append)
    for col, value in enumerate(("0017", "=1+1", "12.345")):
        review.table_widget.item(0, col).setText(value)
    review._on_save_clicked()
    path = ExcelGenerator(tmp_path).generate_excel(saved[0])
    ws = openpyxl.load_workbook(path).active
    assert ws["A1"].value == "0017"
    assert ws["B1"].value == "=1+1" and ws["B1"].data_type == "s"
    assert ws["C1"].value == 12.345 and ws["C1"].number_format.endswith(".000")
    review.close()


def test_notes_keep_widely_spaced_words_in_the_same_row(tmp_path):
    from ink2excel.core.document_layout import DocumentLayoutAnalyzer
    binary = np.full((150, 300), 255, dtype=np.uint8)
    for top in (10, 65, 118):
        binary[top:top+18, 25:80] = 0
        binary[top:top+18, 170:245] = 0
    table = DocumentLayoutAnalyzer().analyze_layout(binary, force_mode="notes").table_layout
    assert (table.num_rows, table.num_cols) == (3, 1)
