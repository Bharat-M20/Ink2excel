# Ink2Excel

Read handwritten English and numbers from photos, check the values against the page, and save an editable Excel workbook. Both Android and desktop run recognition locally.

## Android

[Download the Android 1.5.0 test APK](Ink2Excel.apk) · [Installation and build guide](android/README_ANDROID.md)

Open the app, take or choose a photo, then select **Table** for grids or aligned columns, or **Notes** for one row per line. Tap **Read handwriting**, review the result, then tap **Save Excel file**. The native app works without a computer or local server.

**Cloud assist** optionally sends the displayed crop to a private server and your choice of OpenAI or Google Gemini after you approve each scan. It checks the result against the offline reading. The server requires separate setup. [Private server guide](cloud/README.md).

Use **Crop** to select just the part of the photo you need. Keep column headers in view for tables. Table mode follows the grid and separates blue pen strokes from coloured ruling. If it detects an Amount column and a final Total row, it compares them during review. Use **Save & next** to review highlighted cells. Choose **Text** to copy, share, save or print the edited text.

## Desktop

From a Windows PowerShell prompt in the repository, use Python 3.11 or 3.12.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-desktop.txt
.\.venv\Scripts\python.exe run.py
```

Choose a photo and the layout, then click **Convert to Excel**. Check the original crops and edit cells before saving. Workbooks go to Downloads when available. The default English recognizer is packaged with the repository. Legacy TrOCR weights are optional.

## Recognition checks

The following results measure offline recognition only. Cloud accuracy has not been measured.

The four generated table examples in this repository contain 73 cells. The desktop pipeline matched 72 and the Android scanner on the host JVM matched 71, including numeric formatting. Real handwriting is more difficult.

On 100 English handwriting lines from [IAM](https://huggingface.co/datasets/Teklia/IAM-line) (test rows 100–199), Android Notes mode on the host JVM made 273 character errors in 3,412 reference characters (8.00%), down from 302 (8.85%) with version 1.3.0. This is edit distance after removing spaces and punctuation and ignoring case. It measures single lines only. Full pages, table layout, exact amounts and unusual names need separate testing. [Run your own benchmark](android/README_ANDROID.md#measure-recognition).

Check amounts, dates, names and identifiers even when a cell has no warning. For long notes, review spaces between words. Images with merged cells or irregular alignment may need manual edits or a tighter crop.

## Development

Install requirements.txt for the complete desktop development environment. Run `python -m pytest` from the repository root. Windows packaging uses `python scripts/build_package.py` and the bundled recognition assets. See [model notices](ink2excel/resources/ocr/NOTICE.txt) for the sources and hashes. The optional Android digit model can be rebuilt with PyTorch 2.8, ONNX 1.18 and `python scripts/train_digits.py path/to/mnist.npz`.

## Project Structure

```
INK2XL/
├── android/                    # Native Android app and host scanner tests
├── requirements.txt            # Project dependencies
├── README.md                   # Documentation & setup guide
├── run.py                      # Application launcher
│
├── ink2excel/                  # Core application package
│   ├── app.py                  # Application entry point & Qt lifecycle
│   ├── ui/                     # PySide6 desktop interface
│   │   ├── main_window.py      # Primary window & navigation shell
│   │   ├── upload_widget.py    # Drag-and-drop & file selector (Phase 2)
│   │   ├── preview_widget.py   # Image viewer & zoom (Phase 2)
│   │   └── review_widget.py    # Table editor & confidence flags (Phase 7)
│   │
│   ├── core/                   # Image & table processing pipeline
│   │   ├── image_loader.py     # Image validation & loading
│   │   ├── preprocessing.py    # OpenCV enhancement & perspective correction
│   │   ├── table_detection.py  # Ruled & unruled table structure detection
│   │   ├── handwriting_recognition.py # Offline OCR engine wrapper
│   │   ├── table_reconstruction.py   # Row/column alignment & matrix assembly
│   │   ├── mixed_content.py    # Type inference and validation
│   │   └── conversion_pipeline.py    # Async worker & pipeline orchestrator
│   │
│   ├── export/                 # Output generators
│   │   └── excel_generator.py  # OpenPyXL formatted workbook generation
│   │
│   ├── models/                 # Model management
│   │   ├── english_ocr.py      # Bundled PP-OCRv5 inference
│   │   └── model_loader.py     # Optional legacy TrOCR weights
│   │
│   └── utils/                  # Cross-cutting utilities
│       ├── paths.py            # Platform directories & safe path handling
│       └── logging_config.py   # Rotating log file configuration
│
└── tests/                      # Automated test suite
    └── test_app_foundation.py  # Architecture & window verification tests
```

---
