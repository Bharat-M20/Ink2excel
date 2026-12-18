# Ink2Excel — Offline Handwriting to Excel Desktop Application

Ink2Excel is a production-quality Windows desktop application designed to convert photographs or scanned images of handwritten tables into structured Microsoft Excel spreadsheets (`.xlsx`).

Designed specifically for non-technical users, it requires no cloud services, no API keys, and no subscriptions. All document analysis and handwriting recognition occur 100% locally and offline on your computer.

---

## Key Features

- **100% Offline & Private**: No images, extracted data, or documents are ever uploaded to external servers.
- **Simple, Intuitive Interface**: Drag and drop an image, click **Convert to Excel**, and view your spreadsheet.
- **Automatic Output Management**: Converted files are neatly organized in `Documents/Ink2Excel` with clean timestamped filenames.
- **Zero Terminal Distractions**: Designed with clear dialogs and readable UI so non-technical users never see command prompts or cryptic error codes.

---

## Project Structure

```
INK2XL/
├── .venv/                      # Python virtual environment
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
│   │   ├── data_validation.py  # Type inference, uncertainty tagging
│   │   └── conversion_pipeline.py    # Async worker & pipeline orchestrator
│   │
│   ├── export/                 # Output generators
│   │   └── excel_generator.py  # OpenPyXL formatted workbook generation
│   │
│   ├── models/                 # Model management
│   │   └── model_loader.py     # Local weights loading & offline verification
│   │
│   └── utils/                  # Cross-cutting utilities
│       ├── paths.py            # Platform directories & safe path handling
│       └── logging_config.py   # Rotating log file configuration
│
└── tests/                      # Automated test suite
    └── test_app_foundation.py  # Architecture & window verification tests
```

---

## Setup and Installation

### Prerequisites

- Windows 10 or Windows 11 (64-bit)
- Python 3.11 (installed at `C:\Users\Admin\AppData\Local\Programs\Python\Python311`)

### 1. Activate Virtual Environment

Open PowerShell in the project directory:

```powershell
.\.venv\Scripts\Activate.ps1
```

*(If `.venv` is not yet created, create it via `python -m venv .venv`)*

### 2. Install Dependencies

```powershell
pip install -r requirements.txt
```

### 3. Run the Application

```powershell
python run.py
```

### 4. Run Automated Tests

```powershell
pytest
```

---

## Development Phases

- [x] **Phase 1: Project Architecture & PySide6 Foundation**
- [x] **Phase 2: Image Upload, Drag-and-Drop, Preview & Validation**
- [x] **Phase 3: OpenCV Preprocessing Pipeline & Image Enhancement**
- [x] **Phase 4: Local Handwriting Recognition (TrOCR Offline)**
- [x] **Phase 5: Ruled & Unruled Table Detection & Reconstruction**
- [x] **Phase 6: Professional Excel File Generation (OpenPyXL)**
- [x] **Phase 7: Interactive Review Screen & End-to-End Pipeline** *(Current)*
- [ ] **Phase 8: End-to-End Real Document Testing & Optimization**
- [ ] **Phase 9: Windows Packaging (PyInstaller Executable)**
- [ ] **Phase 10: Clean-Environment Verification & Delivery**
