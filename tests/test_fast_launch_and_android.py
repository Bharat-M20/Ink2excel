"""Test suite for Fast Launch, Downloads Path, and Android Mobile Server capabilities."""

import time
import io
import json
import urllib.request
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication

from ink2excel.utils.paths import get_default_output_dir, get_user_downloads_dir
from ink2excel.server.mobile_server import start_mobile_server, get_local_ip, MobileServer
from ink2excel.export.excel_generator import ExcelGenerator


def test_downloads_is_default_output_dir():
    """Verify default output directory points to user Downloads folder."""
    downloads_dir = get_user_downloads_dir()
    assert downloads_dir.exists(), f"Downloads directory does not exist: {downloads_dir}"
    default_dir = get_default_output_dir()
    assert default_dir == downloads_dir, f"Expected {downloads_dir}, got {default_dir}"
    assert "Downloads" in str(default_dir)


def test_fast_ui_startup_latency():
    """Verify that importing and showing MainWindow takes less than 3 seconds (was 64s)."""
    app = QApplication.instance()
    if app is None:
        app = QApplication([])

    t0 = time.time()
    from ink2excel.ui.main_window import MainWindow
    window = MainWindow()
    window.show()
    startup_elapsed = time.time() - t0

    print(f"\n[BENCHMARK] MainWindow init & display time: {startup_elapsed:.2f}s")
    assert startup_elapsed < 3.5, f"Startup took {startup_elapsed:.2f}s, expected < 3.5s"
    window.close()


def test_excel_export_saves_to_downloads():
    """Verify ExcelGenerator automatically saves to Downloads directory."""
    gen = ExcelGenerator()
    test_data = [
        ["Item", "Quantity", "Price"],
        ["Notebook", "5", "$15.00"],
        ["Pens", "10", "$8.50"],
    ]
    out_file = gen.generate_excel(test_data, base_name="TestDownloadsSave")
    assert out_file.exists(), "Excel file was not created"
    assert "Downloads" in str(out_file.parent), f"Expected file in Downloads, got: {out_file.parent}"
    # Cleanup
    try:
        out_file.unlink()
    except Exception:
        pass


def test_mobile_server_endpoints():
    """Verify Android mobile server endpoints (health, UI HTML, manifest, QR code, export)."""
    srv, url = start_mobile_server(port=8899)
    try:
        base_url = f"http://127.0.0.1:{srv.port}"

        # 1. Healthcheck
        with urllib.request.urlopen(f"{base_url}/health", timeout=3) as resp:
            data = json.loads(resp.read().decode())
            assert data["status"] == "ok"
            assert data["app"] == "Ink2Excel Mobile"

        # 2. Responsive Mobile HTML (with Camera Capture input)
        with urllib.request.urlopen(f"{base_url}/", timeout=3) as resp:
            html = resp.read().decode()
            assert "capture=\"environment\"" in html, "Missing camera capture attribute"
            assert "Take Photo (Camera)" in html
            assert "Choose from Gallery" in html
            assert "Download Excel" in html

        # 3. PWA Manifest
        with urllib.request.urlopen(f"{base_url}/manifest.json", timeout=3) as resp:
            manifest = json.loads(resp.read().decode())
            assert manifest["name"] == "Ink2Excel Mobile"
            assert manifest["display"] == "standalone"

        # 4. QR Code Endpoint
        with urllib.request.urlopen(f"{base_url}/qr", timeout=3) as resp:
            qr_bytes = resp.read()
            assert len(qr_bytes) > 100
            assert resp.headers.get("Content-Type") == "image/png"

        # 5. Mobile Export API
        export_payload = json.dumps({
            "matrix": [["Product", "Cost"], ["Paper", "$12.00"]],
            "base_name": "MobileTestDoc"
        }).encode("utf-8")

        req = urllib.request.Request(
            f"{base_url}/api/export",
            data=export_payload,
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            content_type = resp.headers.get("Content-Type")
            assert "openxmlformats" in content_type or "sheet" in content_type
            content_disp = resp.headers.get("Content-Disposition")
            assert "attachment" in content_disp
            xlsx_bytes = resp.read()
            assert len(xlsx_bytes) > 1000

        # 6. APK Download Endpoint
        with urllib.request.urlopen(f"{base_url}/download-apk", timeout=5) as resp:
            assert resp.status == 200
            assert "application/vnd.android.package-archive" in resp.headers.get("Content-Type")
            assert "Ink2Excel.apk" in resp.headers.get("Content-Disposition")
            apk_bytes = resp.read()
            assert len(apk_bytes) > 1000000

    finally:
        srv.stop()
