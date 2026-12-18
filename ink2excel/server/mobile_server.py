"""Ink2Excel Mobile Server and Android Application Interface.

Provides a full-featured mobile web application optimized for Android devices:
- Native Android camera photo-clicking (<input type="file" capture="environment">)
- Gallery photo picker
- 16-stage offline intelligent document understanding pipeline
- Touch-friendly editable table review interface
- Direct download of formatted .xlsx spreadsheets to the Android Downloads folder
- PWA (Progressive Web App) manifest for 'Add to Home Screen' installation
- QR Code generation for instant 1-scan mobile pairing from desktop
"""

import io
import os
import sys
import json
import time
import socket
import cgi
import tempfile
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Optional, Dict, Any, Tuple

from ink2excel.utils.logging_config import setup_logging
from ink2excel.utils.paths import get_default_output_dir

logger = setup_logging()

def get_local_ip() -> str:
    """Detect LAN IP address of current machine for mobile connection."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
    except Exception:
        ip = "127.0.0.1"
    finally:
        s.close()
    return ip


MOBILE_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
  <meta name="theme-color" content="#1a73e8">
  <meta name="apple-mobile-web-app-capable" content="yes">
  <meta name="apple-mobile-web-app-status-bar-style" content="default">
  <meta name="apple-mobile-web-app-title" content="Ink2Excel">
  <link rel="manifest" href="/manifest.json">
  <title>Ink2Excel Mobile - Handwritten Table Scanner</title>
  <style>
    :root {
      --primary: #1a73e8;
      --primary-hover: #1557b0;
      --primary-light: #e8f0fe;
      --success: #1e8e3e;
      --success-hover: #137333;
      --text: #202124;
      --text-muted: #5f6368;
      --border: #dadce0;
      --bg: #f8fafc;
      --card-bg: #ffffff;
      --uncertain-bg: #fef9c3;
      --uncertain-border: #facc15;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }
    body { background-color: var(--bg); color: var(--text); min-height: 100vh; display: flex; flex-direction: column; }
    
    /* Header */
    header {
      background: var(--card-bg);
      border-bottom: 1px solid var(--border);
      padding: 14px 20px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      position: sticky;
      top: 0;
      z-index: 100;
      box-shadow: 0 1px 3px rgba(0,0,0,0.05);
    }
    .brand { display: flex; align-items: center; gap: 10px; }
    .brand-icon {
      width: 34px; height: 34px;
      background: var(--primary);
      color: white;
      border-radius: 8px;
      display: flex;
      align-items: center;
      justify-content: center;
      font-weight: bold;
      font-size: 18px;
    }
    .brand-title { font-size: 18px; font-weight: 700; color: var(--primary); }
    .brand-badge {
      font-size: 11px;
      background: #e6f4ea;
      color: var(--success);
      padding: 4px 8px;
      border-radius: 12px;
      font-weight: 600;
    }

    /* Container */
    main { flex: 1; padding: 16px; max-width: 680px; margin: 0 auto; width: 100%; }

    /* Cards */
    .card {
      background: var(--card-bg);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 20px;
      margin-bottom: 16px;
      box-shadow: 0 2px 6px rgba(0,0,0,0.03);
    }

    h2 { font-size: 16px; font-weight: 600; margin-bottom: 8px; color: var(--text); }
    p.hint { font-size: 13px; color: var(--text-muted); margin-bottom: 16px; line-height: 1.4; }

    /* Action Buttons */
    .btn-group { display: flex; flex-direction: column; gap: 12px; }
    .btn {
      display: flex;
      align-items: center;
      justify-content: center;
      gap: 10px;
      padding: 14px 20px;
      border-radius: 12px;
      border: none;
      font-size: 15px;
      font-weight: 600;
      cursor: pointer;
      text-align: center;
      text-decoration: none;
      transition: background 0.15s ease, transform 0.05s ease;
      touch-action: manipulation;
    }
    .btn:active { transform: scale(0.98); }
    .btn-primary { background: var(--primary); color: white; }
    .btn-primary:hover { background: var(--primary-hover); }
    .btn-camera {
      background: linear-gradient(135deg, #1a73e8 0%, #1557b0 100%);
      color: white;
      box-shadow: 0 4px 12px rgba(26,115,232,0.3);
      padding: 16px 20px;
      font-size: 16px;
    }
    .btn-secondary {
      background: #f1f3f4;
      color: #3c4043;
      border: 1px solid #dadce0;
    }
    .btn-success { background: var(--success); color: white; box-shadow: 0 4px 12px rgba(30,142,62,0.3); }
    .btn-success:hover { background: var(--success-hover); }
    .btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text-muted); }

    /* Hidden File Inputs */
    input[type="file"] { display: none; }

    /* Image Preview */
    #previewSection { display: none; text-align: center; }
    .img-preview-box {
      position: relative;
      background: #000;
      border-radius: 12px;
      overflow: hidden;
      margin-bottom: 14px;
      max-height: 340px;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .img-preview-box img {
      width: 100%;
      height: auto;
      max-height: 340px;
      object-fit: contain;
      display: block;
    }
    .preview-actions { display: flex; gap: 10px; margin-bottom: 14px; }

    /* Progress State */
    #progressSection { display: none; text-align: center; padding: 30px 10px; }
    .spinner {
      width: 48px;
      height: 48px;
      border: 4px solid var(--primary-light);
      border-top-color: var(--primary);
      border-radius: 50%;
      animation: spin 0.8s linear infinite;
      margin: 0 auto 18px;
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    .progress-title { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
    .progress-detail { font-size: 13px; color: var(--text-muted); }

    /* Review Screen */
    #reviewSection { display: none; }
    .meta-box {
      background: var(--primary-light);
      border-radius: 10px;
      padding: 10px 14px;
      margin-bottom: 14px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .meta-title { font-size: 15px; font-weight: 700; color: #174ea6; }
    .meta-subtitle { font-size: 12px; color: #3c4043; }

    /* Table Container */
    .table-container {
      overflow-x: auto;
      border: 1px solid var(--border);
      border-radius: 10px;
      margin-bottom: 16px;
      -webkit-overflow-scrolling: touch;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
      background: white;
    }
    th, td {
      border: 1px solid #e2e8f0;
      padding: 10px 12px;
      text-align: left;
      white-space: nowrap;
    }
    th {
      background: #f1f5f9;
      color: #0f172a;
      font-weight: 600;
      position: sticky;
      top: 0;
    }
    td[contenteditable="true"] {
      cursor: text;
      outline: none;
    }
    td[contenteditable="true"]:focus {
      background: #e8f0fe !important;
      box-shadow: inset 0 0 0 2px var(--primary);
    }
    td.uncertain {
      background-color: var(--uncertain-bg);
      border: 1px solid var(--uncertain-border);
      font-weight: 500;
    }
    .legend {
      display: flex;
      align-items: center;
      gap: 6px;
      font-size: 12px;
      color: #854d0e;
      background: #fef9c3;
      padding: 8px 12px;
      border-radius: 8px;
      margin-bottom: 14px;
    }
    .legend-box {
      width: 12px; height: 12px;
      background: var(--uncertain-bg);
      border: 1px solid var(--uncertain-border);
      border-radius: 3px;
    }

    /* Footer */
    footer {
      text-align: center;
      padding: 16px;
      font-size: 12px;
      color: var(--text-muted);
      margin-top: auto;
    }
  </style>
</head>
<body>

  <!-- Top Header -->
  <header>
    <div class="brand">
      <div class="brand-icon">I</div>
      <div>
        <div class="brand-title">Ink2Excel Mobile</div>
      </div>
    </div>
    <div class="brand-badge">● Offline AI</div>
  </header>

  <main>
    <!-- Screen 1: Capture & Upload Options -->
    <div id="uploadCard" class="card">
      <h2>Scan Handwritten Table</h2>
      <p class="hint">Take a clear photo with your phone camera or select an existing image from your gallery.</p>

      <div class="btn-group">
        <!-- Direct Camera Photo-Clicking (Android Shutter) -->
        <label for="cameraInput" class="btn btn-camera">
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/>
            <circle cx="12" cy="13" r="4"/>
          </svg>
          Take Photo (Camera)
        </label>
        <input type="file" id="cameraInput" accept="image/*" capture="environment">

        <!-- Gallery / File Selection -->
        <label for="galleryInput" class="btn btn-secondary">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <rect x="3" y="3" width="18" height="18" rx="2" ry="2"/>
            <circle cx="8.5" cy="8.5" r="1.5"/>
            <polyline points="21 15 16 10 5 21"/>
          </svg>
          Choose from Gallery
        </label>
        <input type="file" id="galleryInput" accept="image/*">
      </div>
    </div>

    <!-- Screen 2: Image Preview & Confirmation -->
    <div id="previewSection" class="card">
      <h2>Photo Preview</h2>
      <p class="hint">Ensure all rows and columns are clearly visible before converting.</p>
      
      <div class="img-preview-box">
        <img id="previewImg" src="" alt="Captured Table">
      </div>

      <div class="preview-actions">
        <button id="btnRetake" class="btn btn-secondary" style="flex:1;">Retake</button>
        <button id="btnConvert" class="btn btn-primary" style="flex:2;">Convert to Excel</button>
      </div>
    </div>

    <!-- Screen 3: Processing & Progress -->
    <div id="progressSection" class="card">
      <div class="spinner"></div>
      <div class="progress-title" id="progressStatus">Reading Document Structure...</div>
      <div class="progress-detail" id="progressStage">Applying local TrOCR intelligence</div>
    </div>

    <!-- Screen 4: Interactive Review & Excel Download -->
    <div id="reviewSection" class="card">
      <h2>Table Extracted Successfully</h2>
      <p class="hint">Tap any cell to edit. Downloaded spreadsheet is stored directly in your device's <b>Downloads</b> folder.</p>

      <div id="metaBox" class="meta-box" style="display:none;">
        <div id="docTitle" class="meta-title"></div>
        <div id="docDate" class="meta-subtitle"></div>
      </div>

      <div id="uncertainLegend" class="legend" style="display:none;">
        <div class="legend-box"></div>
        <span>Yellow cells have lower OCR confidence &mdash; verify carefully</span>
      </div>

      <div class="table-container">
        <table id="resultTable">
          <thead id="tableHead"></thead>
          <tbody id="tableBody"></tbody>
        </table>
      </div>

      <div class="btn-group">
        <!-- Direct Android Download Button -->
        <button id="btnDownloadExcel" class="btn btn-success">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
            <polyline points="7 10 12 15 17 10"/>
            <line x1="12" y1="15" x2="12" y2="3"/>
          </svg>
          Download Excel Spreadsheet (.xlsx)
        </button>

        <button id="btnScanAnother" class="btn btn-outline">
          Scan Another Document
        </button>
      </div>
    </div>

    <div style="text-align: center; margin: 24px 0 12px 0;">
      <a href="/download-apk" style="display: inline-flex; align-items: center; gap: 8px; padding: 10px 18px; background: #e8f0fe; color: #1a73e8; text-decoration: none; border-radius: 20px; font-size: 13px; font-weight: 600; border: 1px solid #c2e7ff; box-shadow: 0 1px 3px rgba(0,0,0,0.06);">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
          <polyline points="7 10 12 15 17 10"/>
          <line x1="12" y1="15" x2="12" y2="3"/>
        </svg>
        Download Android App (.apk)
      </a>
    </div>
  </main>

  <footer>
    Ink2Excel &bull; Local &amp; Private &bull; Windows &amp; Android
  </footer>

  <script>
    let selectedFile = null;
    let tableData = [];

    const cameraInput = document.getElementById('cameraInput');
    const galleryInput = document.getElementById('galleryInput');
    const uploadCard = document.getElementById('uploadCard');
    const previewSection = document.getElementById('previewSection');
    const previewImg = document.getElementById('previewImg');
    const btnRetake = document.getElementById('btnRetake');
    const btnConvert = document.getElementById('btnConvert');
    const progressSection = document.getElementById('progressSection');
    const progressStatus = document.getElementById('progressStatus');
    const progressStage = document.getElementById('progressStage');
    const reviewSection = document.getElementById('reviewSection');
    const resultTable = document.getElementById('resultTable');
    const tableHead = document.getElementById('tableHead');
    const tableBody = document.getElementById('tableBody');
    const btnDownloadExcel = document.getElementById('btnDownloadExcel');
    const btnScanAnother = document.getElementById('btnScanAnother');
    const metaBox = document.getElementById('metaBox');
    const docTitle = document.getElementById('docTitle');
    const docDate = document.getElementById('docDate');
    const uncertainLegend = document.getElementById('uncertainLegend');

    // Handle File Selection (Camera or Gallery)
    function handleFile(file) {
      if (!file) return;
      selectedFile = file;
      const reader = new FileReader();
      reader.onload = (e) => {
        previewImg.src = e.target.result;
        uploadCard.style.display = 'none';
        previewSection.style.display = 'block';
        reviewSection.style.display = 'none';
      };
      reader.readAsDataURL(file);
    }

    cameraInput.addEventListener('change', (e) => handleFile(e.target.files[0]));
    galleryInput.addEventListener('change', (e) => handleFile(e.target.files[0]));

    btnRetake.addEventListener('click', () => {
      selectedFile = null;
      cameraInput.value = '';
      galleryInput.value = '';
      uploadCard.style.display = 'block';
      previewSection.style.display = 'none';
      reviewSection.style.display = 'none';
    });

    btnScanAnother.addEventListener('click', () => {
      btnRetake.click();
    });

    // Run Conversion via API
    btnConvert.addEventListener('click', async () => {
      if (!selectedFile) return;

      previewSection.style.display = 'none';
      progressSection.style.display = 'block';

      // Progressive status updates
      const stages = [
        ["Assessing Image Quality...", "Checking sharpness, lighting, and orientation"],
        ["Detecting Table Grid...", "Locating table boundary, rows, and columns"],
        ["Recognizing Handwriting...", "Transcribing text with local TrOCR intelligence"],
        ["Reconstructing Table...", "Aligning headers, validating dates and numbers"]
      ];
      let stageIdx = 0;
      const stageTimer = setInterval(() => {
        stageIdx = (stageIdx + 1) % stages.length;
        progressStatus.textContent = stages[stageIdx][0];
        progressStage.textContent = stages[stageIdx][1];
      }, 1800);

      const formData = new FormData();
      formData.append('file', selectedFile);

      try {
        const response = await fetch('/api/convert', {
          method: 'POST',
          body: formData
        });
        clearInterval(stageTimer);

        if (!response.ok) {
          const errData = await response.json().catch(() => ({}));
          throw new Error(errData.error || 'Conversion failed. Please ensure the document is clear.');
        }

        const data = await response.json();
        progressSection.style.display = 'none';
        renderReview(data);

      } catch (err) {
        clearInterval(stageTimer);
        progressSection.style.display = 'none';
        alert(err.message || 'Error converting document');
        previewSection.style.display = 'block';
      }
    });

    // Render Review Table
    function renderReview(data) {
      tableHead.innerHTML = '';
      tableBody.innerHTML = '';
      tableData = [];

      // Document Title / Date
      if (data.title || data.date) {
        metaBox.style.display = 'flex';
        docTitle.textContent = data.title ? ("📄 " + data.title) : "";
        docDate.textContent = data.date ? ("📅 " + data.date) : "";
      } else {
        metaBox.style.display = 'none';
      }

      // Uncertain cells set
      const uncertainSet = new Set((data.uncertain_cells || []).map(p => `${p[0]},${p[1]}`));
      if (uncertainSet.size > 0) {
        uncertainLegend.style.display = 'flex';
      } else {
        uncertainLegend.style.display = 'none';
      }

      // Header row
      const headerRow = document.createElement('tr');
      const headers = data.headers || [];
      headers.forEach((h, colIdx) => {
        const th = document.createElement('th');
        th.contentEditable = "true";
        th.textContent = h;
        headerRow.appendChild(th);
      });
      tableHead.appendChild(headerRow);

      // Data rows
      const rows = data.rows || [];
      rows.forEach((row, rowIdx) => {
        const tr = document.createElement('tr');
        row.forEach((cellVal, colIdx) => {
          const td = document.createElement('td');
          td.contentEditable = "true";
          td.textContent = cellVal;
          if (uncertainSet.has(`${rowIdx},${colIdx}`)) {
            td.className = "uncertain";
          }
          tr.appendChild(td);
        });
        tableBody.appendChild(tr);
      });

      reviewSection.style.display = 'block';
      reviewSection.scrollIntoView({ behavior: 'smooth' });
    }

    // Extract current edited table matrix
    function getEditedMatrix() {
      const matrix = [];
      // Header
      const headerCells = tableHead.querySelectorAll('th');
      if (headerCells.length > 0) {
        const headerRow = Array.from(headerCells).map(c => c.textContent.trim());
        matrix.push(headerRow);
      }
      // Rows
      const bodyRows = tableBody.querySelectorAll('tr');
      bodyRows.forEach(tr => {
        const rowData = Array.from(tr.querySelectorAll('td')).map(c => c.textContent.trim());
        matrix.push(rowData);
      });
      return matrix;
    }

    // Download Formatted Excel file
    btnDownloadExcel.addEventListener('click', async () => {
      const matrix = getEditedMatrix();
      if (matrix.length === 0) return;

      btnDownloadExcel.textContent = "Generating Spreadsheet...";
      btnDownloadExcel.disabled = true;

      try {
        const response = await fetch('/api/export', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            matrix: matrix,
            base_name: "Converted_Document"
          })
        });

        if (!response.ok) throw new Error("Excel export failed");

        // Blob download for Android Chrome & mobile browsers
        const blob = await response.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.style.display = 'none';
        a.href = url;
        const now = new Date();
        const timestamp = now.toISOString().slice(0, 10) + "_" + now.getHours() + now.getMinutes();
        a.download = `Ink2Excel_Table_${timestamp}.xlsx`;
        document.body.appendChild(a);
        a.click();
        window.URL.revokeObjectURL(a);
        document.body.removeChild(a);

        btnDownloadExcel.innerHTML = `
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <polyline points="20 6 9 17 4 12"/>
          </svg>
          Downloaded to Android Downloads!
        `;
        setTimeout(() => {
          btnDownloadExcel.innerHTML = `
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
              <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
              <polyline points="7 10 12 15 17 10"/>
              <line x1="12" y1="15" x2="12" y2="3"/>
            </svg>
            Download Excel Spreadsheet (.xlsx)
          `;
          btnDownloadExcel.disabled = false;
        }, 3000);

      } catch (err) {
        alert("Export failed: " + err.message);
        btnDownloadExcel.disabled = false;
      }
    });
  </script>
</body>
</html>
"""

PWA_MANIFEST = {
    "name": "Ink2Excel Mobile",
    "short_name": "Ink2Excel",
    "description": "Scan and convert handwritten tables into Excel spreadsheets with offline AI.",
    "start_url": "/",
    "display": "standalone",
    "background_color": "#f8fafc",
    "theme_color": "#1a73e8",
    "orientation": "portrait-primary",
    "icons": [
        {
            "src": "/qr",
            "sizes": "192x192",
            "type": "image/png"
        }
    ]
}


class MobileRequestHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the Ink2Excel Mobile Android application."""

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress default stdout access logging to keep console clean."""
        pass

    def do_GET(self) -> None:
        """Handle GET requests for mobile web UI, manifest, and QR code."""
        if self.path == "/" or self.path.startswith("/?"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(MOBILE_HTML.encode("utf-8"))

        elif self.path == "/manifest.json":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(PWA_MANIFEST).encode("utf-8"))

        elif self.path == "/qr":
            self.serve_qr_code()

        elif self.path in ("/download-apk", "/Ink2Excel.apk", "/app.apk"):
            apk_path = Path(__file__).resolve().parent.parent.parent / "Ink2Excel.apk"
            if not apk_path.exists():
                apk_path = Path(__file__).resolve().parent.parent.parent / "dist" / "Ink2Excel" / "Ink2Excel.apk"
            if apk_path.exists():
                with open(apk_path, "rb") as f:
                    apk_bytes = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.android.package-archive")
                self.send_header("Content-Disposition", 'attachment; filename="Ink2Excel.apk"')
                self.send_header("Content-Length", str(len(apk_bytes)))
                self.end_headers()
                self.wfile.write(apk_bytes)
            else:
                self.send_error(404, "APK file not found")

        elif self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "app": "Ink2Excel Mobile"}).encode("utf-8"))

        else:
            self.send_error(404, "Not Found")

    def serve_qr_code(self) -> None:
        """Generate and serve a PNG QR code for easy camera scanning."""
        try:
            import qrcode
            host_header = self.headers.get("Host", f"{get_local_ip()}:8080")
            url = f"http://{host_header}"
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_L,
                box_size=8,
                border=2,
            )
            qr.add_data(url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            png_bytes = buf.getvalue()

            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png_bytes)))
            self.end_headers()
            self.wfile.write(png_bytes)
        except Exception as exc:
            logger.error("Failed to generate QR code: %s", exc)
            self.send_error(500, "Could not generate QR")

    def do_POST(self) -> None:
        """Handle POST requests for table conversion and Excel export."""
        if self.path == "/api/convert":
            self.handle_convert()
        elif self.path == "/api/export":
            self.handle_export()
        else:
            self.send_error(404, "Endpoint not found")

    def handle_convert(self) -> None:
        """Accept uploaded photo from Android camera or gallery and run document understanding."""
        try:
            content_type = self.headers.get("Content-Type", "")
            if not content_type.startswith("multipart/form-data"):
                self.send_error(400, "Expected multipart/form-data")
                return

            # Parse multipart upload
            form = cgi.FieldStorage(
                fp=self.rfile,
                headers=self.headers,
                environ={
                    "REQUEST_METHOD": "POST",
                    "CONTENT_TYPE": self.headers["Content-Type"],
                }
            )

            if "file" not in form:
                self.send_error(400, "Missing 'file' field")
                return

            file_item = form["file"]
            raw_bytes = file_item.file.read()

            # Save temporarily to run through pipeline
            with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tmp:
                tmp_path = Path(tmp.name)
                tmp.write(raw_bytes)

            logger.info("Processing mobile document upload: %s (%d bytes)", tmp_path, len(raw_bytes))

            # Run intelligent document understanding pipeline
            from ink2excel.core.document_understanding import IntelligentDocumentPipeline
            pipeline = IntelligentDocumentPipeline()
            doc_result = pipeline.process_document(tmp_path)

            try:
                tmp_path.unlink()
            except Exception:
                pass

            # Format response payload safely
            title_text = ""
            date_text = ""
            heading = getattr(doc_result, "heading", None)
            if heading is None and hasattr(doc_result, "structured_doc"):
                heading = getattr(doc_result.structured_doc, "heading", None)
            if heading:
                title_text = getattr(heading, "title", "") or ""
                date_text = getattr(heading, "date", "") or ""
            table = doc_result.table

            if table is not None and table.num_rows > 0:
                matrix = table.data if hasattr(table, "data") else (getattr(table, "matrix", []))
                headers = matrix[0] if len(matrix) > 0 else []
                rows = matrix[1:] if len(matrix) > 1 else []
                uncertain_cells = []
                for u in getattr(table, "uncertain_cells", []):
                    r = getattr(u, "row_idx", u[0] if isinstance(u, (list, tuple)) else None)
                    c = getattr(u, "col_idx", u[1] if isinstance(u, (list, tuple)) else None)
                    if r is not None and c is not None and r > 0:
                        uncertain_cells.append([r - 1, c])
            else:
                headers = ["Column 1", "Column 2"]
                rows = [["(No table detected)", "Please try with a clearer photo"]]
                uncertain_cells = []

            resp_payload = {
                "success": True,
                "title": title_text,
                "date": date_text,
                "headers": headers,
                "rows": rows,
                "uncertain_cells": uncertain_cells,
                "row_count": len(rows),
                "col_count": len(headers),
            }

            resp_bytes = json.dumps(resp_payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(resp_bytes)))
            self.end_headers()
            self.wfile.write(resp_bytes)

        except Exception as exc:
            logger.error("Error in mobile convert handler: %s", exc, exc_info=True)
            err_json = json.dumps({"success": False, "error": str(exc)}).encode("utf-8")
            self.send_response(500)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(err_json)))
            self.end_headers()
            self.wfile.write(err_json)

    def handle_export(self) -> None:
        """Generate formatted Excel workbook and stream directly for Android download."""
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            body_bytes = self.rfile.read(content_length)
            req_data = json.loads(body_bytes.decode("utf-8"))

            matrix = req_data.get("matrix", [])
            base_name = req_data.get("base_name", "Ink2Excel_Export")

            from ink2excel.export.excel_generator import ExcelGenerator
            gen = ExcelGenerator()

            out_path = gen.generate_excel(
                table_input=matrix,
                base_name=base_name,
            )
            logger.info("Generated spreadsheet for mobile at: %s", out_path)
            xlsx_data = out_path.read_bytes()

            filename = f"{base_name}_{time.strftime('%Y%m%d_%H%M')}.xlsx"

            self.send_response(200)
            self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(xlsx_data)))
            self.end_headers()
            self.wfile.write(xlsx_data)

        except Exception as exc:
            logger.error("Error in mobile export handler: %s", exc, exc_info=True)
            self.send_error(500, f"Export failed: {exc}")


class MobileServer:
    """Manages the background HTTP server for Android / Mobile access."""

    def __init__(self, host: str = "0.0.0.0", port: int = 8080) -> None:
        self.host = host
        self.port = port
        self.httpd: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[threading.Thread] = None
        self._is_running = False

    def start(self) -> str:
        """Start the server in a background daemon thread and return the mobile URL."""
        if self._is_running:
            return self.get_url()

        for test_port in [self.port, 8081, 8082, 8088, 8888, 5000]:
            try:
                self.httpd = ThreadingHTTPServer((self.host, test_port), MobileRequestHandler)
                self.port = test_port
                break
            except OSError:
                continue

        if not self.httpd:
            raise RuntimeError("Could not bind to any mobile server port")

        self._is_running = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

        # Asynchronously warm up the offline handwriting recognition model in background
        def _warmup_model():
            try:
                from ink2excel.models.model_loader import ModelLoader
                ModelLoader.get_instance().load("trocr-base-handwritten")
                logger.info("Background TrOCR model warmup complete.")
            except Exception as e:
                logger.warning("Background TrOCR model warmup skipped: %s", e)

        threading.Thread(target=_warmup_model, daemon=True, name="ModelWarmup").start()

        local_ip = get_local_ip()
        url = f"http://{local_ip}:{self.port}"
        logger.info("Ink2Excel Mobile Server running at: %s", url)
        return url

    def stop(self) -> None:
        """Stop the mobile server."""
        if self.httpd and self._is_running:
            self._is_running = False
            self.httpd.shutdown()
            self.httpd.server_close()
            logger.info("Ink2Excel Mobile Server stopped.")

    def get_url(self) -> str:
        """Return the user-facing mobile URL with local LAN IP."""
        return f"http://{get_local_ip()}:{self.port}"


_global_server: Optional[MobileServer] = None

def start_mobile_server(port: int = 8080) -> Tuple[MobileServer, str]:
    """Start or retrieve the global mobile server instance."""
    global _global_server
    if _global_server is None or not _global_server._is_running:
        _global_server = MobileServer(port=port)
        url = _global_server.start()
    else:
        url = _global_server.get_url()
    return _global_server, url


if __name__ == "__main__":
    port_arg = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    srv, srv_url = start_mobile_server(port=port_arg)
    print(f"\n=======================================================")
    print(f"  Ink2Excel Mobile Server for Android")
    print(f"  URL: {srv_url}")
    print(f"  Open on your Android phone's browser or scan QR code")
    print(f"  Press Ctrl+C to stop")
    print(f"=======================================================\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        srv.stop()
        print("\nServer stopped.")
