"""Background conversion worker for Ink2Excel.

Orchestrates the 16-stage Intelligent Document Understanding Pipeline in a background
QThread to prevent UI freezing:
Image Quality -> Orientation -> Preprocessing -> Layout -> Table Detection -> 
Handwriting Recognition -> Context Correction -> Column Semantics -> Structured Document.
"""

from pathlib import Path
from typing import Optional
from PySide6.QtCore import QObject, Signal, QThread

from ink2excel.core.document_understanding import (
    IntelligentDocumentPipeline,
    DocumentUnderstandingResult,
    StructuredDocument,
)
from ink2excel.core.handwriting_recognition import HandwritingRecognitionService
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()


class ConversionWorker(QObject):
    """Worker object that executes pipeline stages and emits progress updates."""

    progress_changed = Signal(int, str)  # percent (0-100), status message
    conversion_completed = Signal(object) # StructuredDocument or StructuredTable
    conversion_failed = Signal(str)

    def __init__(
        self,
        image_path: Path,
        force_mode: Optional[str] = None,
        recognition_service: Optional[HandwritingRecognitionService] = None,
    ) -> None:
        super().__init__()
        self.image_path = Path(image_path)
        self.force_mode = force_mode
        self.recognition_service = recognition_service

    def run(self) -> None:
        """Execute the intelligent document understanding pipeline sequentially with progress updates."""
        try:
            logger.info("Starting intelligent document conversion for: %s", self.image_path)

            pipeline = IntelligentDocumentPipeline(
                recognition_service=self.recognition_service,
            )

            result: DocumentUnderstandingResult = pipeline.process_document(
                image_source=self.image_path,
                force_mode=self.force_mode,
                progress_callback=self.progress_changed.emit,
            )

            structured_doc = result.structured_doc
            logger.info(
                "Document Understanding complete: %d rows × %d cols, %d uncertain cells, Title='%s', Confidence=%.1f%%",
                structured_doc.num_rows,
                structured_doc.num_cols,
                len(structured_doc.uncertain_cells),
                structured_doc.title.text if structured_doc.title else "[None]",
                result.confidence_report.overall_table_confidence * 100,
            )
            self.conversion_completed.emit(structured_doc)

        except Exception as exc:
            logger.error("Conversion pipeline failed: %s", exc, exc_info=True)
            self.conversion_failed.emit(str(exc))
