"""Build and packaging script for Ink2Excel Windows Desktop Application.

Orchestrates:
1. PyInstaller compilation with Ink2Excel.spec
2. Post-build verification of binaries
3. Offline model bundling (copying models_data into distribution directory)
4. Desktop launcher / installer generation
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = PROJECT_ROOT / "dist" / "Ink2Excel"
MODELS_SRC = PROJECT_ROOT / "models_data"


def build_application():
    print("=" * 80)
    print("INK2EXCEL: WINDOWS DESKTOP PACKAGING (PHASE 9)")
    print("=" * 80)

    # 1. Check source models
    print("\n[Step 1/5] Checking local offline model files...")
    trocr_dir = MODELS_SRC / "trocr-base-handwritten"
    if not (trocr_dir / "config.json").exists():
        print(f"[ERROR] Required model directory missing: {trocr_dir}")
        return False
    print(f"  Found local model files at: {trocr_dir}")

    # 2. Check application icon
    print("\n[Step 2/5] Checking application icon...")
    icon_ico = PROJECT_ROOT / "ink2excel" / "resources" / "icon.ico"
    if not icon_ico.exists():
        print("  Generating icon...")
        from scripts.generate_icon import generate_app_icon
        generate_app_icon()
    print(f"  Application icon verified: {icon_ico}")

    # 3. Run PyInstaller
    print("\n[Step 3/5] Compiling standalone Windows binary with PyInstaller...")
    spec_path = PROJECT_ROOT / "Ink2Excel.spec"
    pyinstaller_exe = PROJECT_ROOT / ".venv" / "Scripts" / "pyinstaller.exe"
    if not pyinstaller_exe.exists():
        pyinstaller_exe = "pyinstaller"

    # Terminate any lingering Ink2Excel process to prevent file lock
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/IM", "Ink2Excel.exe"], capture_output=True, check=False)

    cmd = [
        str(pyinstaller_exe),
        str(spec_path),
        "--noconfirm",
    ]
    print(f"  Command: {' '.join(cmd)}")
    t0 = time.time()
    res = subprocess.run(cmd, cwd=str(PROJECT_ROOT), capture_output=True, text=True)
    if res.returncode != 0:
        print(f"[BUILD ERROR] PyInstaller failed (code {res.returncode}):")
        print(res.stderr[-2000:])
        return False
    print(f"  PyInstaller compilation completed in {time.time() - t0:.1f}s.")

    # 4. Bundle local offline model into distribution
    print("\n[Step 4/5] Bundling offline model files into distribution folder...")
    dist_models = DIST_DIR / "models_data"
    dist_trocr = dist_models / "trocr-base-handwritten"

    if not dist_trocr.exists():
        print(f"  Copying model files from {MODELS_SRC} to {dist_models}...")
        dist_models.mkdir(parents=True, exist_ok=True)
        shutil.copytree(str(MODELS_SRC), str(dist_models), dirs_exist_ok=True)
        print("  Offline model files successfully bundled.")
    else:
        print("  Offline model files already present in distribution folder.")

    # 5. Create Desktop Launcher and Installer Helper
    print("\n[Step 5/5] Creating Windows installer and launcher scripts...")
    create_installer_scripts(DIST_DIR)

    # 6. Verify built package
    exe_file = DIST_DIR / "Ink2Excel.exe"
    if exe_file.exists():
        exe_size_mb = exe_file.stat().st_size / (1024 * 1024)
        print("\n" + "=" * 80)
        print("BUILD SUCCESSFUL!")
        print("=" * 80)
        print(f"  Executable: {exe_file} ({exe_size_mb:.1f} MB)")
        print(f"  Distribution Folder: {DIST_DIR}")
        print(f"  Bundled Model: {dist_trocr} (Ready for 100% offline use)")
        print("=" * 80)
        return True
    else:
        print(f"[ERROR] Executable not found at {exe_file}")
        return False


def create_installer_scripts(dist_dir: Path):
    """Generate convenient installation scripts for non-technical users."""
    icon_src = PROJECT_ROOT / "ink2excel" / "resources" / "icon.ico"
    if icon_src.exists():
        shutil.copy2(str(icon_src), str(dist_dir / "icon.ico"))

    # A. One-click Desktop Shortcut Creator (VBScript)
    vbs_path = dist_dir / "Create_Desktop_Shortcut.vbs"
    vbs_content = """' One-click Desktop Shortcut Installer for Ink2Excel
Set WshShell = CreateObject("WScript.Shell")
strDesktop = WshShell.SpecialFolders("Desktop")
strAppDir = CreateObject("Scripting.FileSystemObject").GetParentFolderName(WScript.ScriptFullName)
strExe = strAppDir & "\\Ink2Excel.exe"
strIcon = strAppDir & "\\icon.ico"

Set oShortcut = WshShell.CreateShortcut(strDesktop & "\\Ink2Excel.lnk")
oShortcut.TargetPath = strExe
oShortcut.WorkingDirectory = strAppDir
oShortcut.Description = "Ink2Excel - Offline Handwritten Table to Excel"
If CreateObject("Scripting.FileSystemObject").FileExists(strIcon) Then
    oShortcut.IconLocation = strIcon
Else
    oShortcut.IconLocation = strExe & ",0"
End If
oShortcut.Save

MsgBox "Ink2Excel Desktop Shortcut has been created successfully!", vbInformation, "Ink2Excel Installer"
"""
    with open(vbs_path, "w", encoding="utf-8") as f:
        f.write(vbs_content)
    print(f"  Created: {vbs_path.name}")

    # B. Portable Launcher Batch Script
    bat_path = dist_dir / "Launch_Ink2Excel.bat"
    bat_content = """@echo off
setlocal
cd /d "%~dp0"
start "" "%~dp0Ink2Excel.exe"
exit
"""
    with open(bat_path, "w", encoding="utf-8") as f:
        f.write(bat_content)
    print(f"  Created: {bat_path.name}")

    # C. Complete Installer Batch Script
    install_path = dist_dir / "Install_Ink2Excel.bat"
    install_content = """@echo off
setlocal
echo ===============================================================================
echo                Ink2Excel - Windows Setup and Shortcut Installer
echo ===============================================================================
echo.

set "APP_DIR=%~dp0"
set "EXE_PATH=%APP_DIR%Ink2Excel.exe"
set "ICON_PATH=%APP_DIR%icon.ico"

if not exist "%EXE_PATH%" (
    echo [ERROR] Ink2Excel.exe not found in "%APP_DIR%".
    echo Please ensure all files remain extracted in the same folder.
    pause
    exit /b 1
)

echo [1/3] Ensuring output documents directory exists...
if not exist "%USERPROFILE%\\Documents\\Ink2Excel" (
    mkdir "%USERPROFILE%\\Documents\\Ink2Excel" 2>nul
)
echo   Output folder ready: %USERPROFILE%\\Documents\\Ink2Excel

echo [2/3] Creating Windows Desktop shortcut...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$s = $ws.CreateShortcut([System.IO.Path]::Combine($ws.SpecialFolders('Desktop'), 'Ink2Excel.lnk')); " ^
  "$s.TargetPath = '%EXE_PATH%'; " ^
  "$s.WorkingDirectory = '%APP_DIR%'; " ^
  "$s.Description = 'Ink2Excel - Offline Handwritten Table to Excel'; " ^
  "if (Test-Path '%ICON_PATH%') { $s.IconLocation = '%ICON_PATH%'; } else { $s.IconLocation = '%EXE_PATH%,0'; }; " ^
  "$s.Save(); "
echo   Desktop shortcut created successfully!

echo [3/3] Creating Start Menu shortcut...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; " ^
  "$startMenu = [System.IO.Path]::Combine($env:APPDATA, 'Microsoft\\Windows\\Start Menu\\Programs'); " ^
  "$s = $ws.CreateShortcut([System.IO.Path]::Combine($startMenu, 'Ink2Excel.lnk')); " ^
  "$s.TargetPath = '%EXE_PATH%'; " ^
  "$s.WorkingDirectory = '%APP_DIR%'; " ^
  "$s.Description = 'Ink2Excel - Offline Handwritten Table to Excel'; " ^
  "if (Test-Path '%ICON_PATH%') { $s.IconLocation = '%ICON_PATH%'; } else { $s.IconLocation = '%EXE_PATH%,0'; }; " ^
  "$s.Save(); "
echo   Start Menu shortcut created successfully!

echo.
echo ===============================================================================
echo INSTALLATION COMPLETE!
echo You can now launch Ink2Excel from your Desktop, Start Menu, or by double-clicking Ink2Excel.exe.
echo ===============================================================================
echo.
pause
"""
    with open(install_path, "w", encoding="utf-8") as f:
        f.write(install_content)
    print(f"  Created: {install_path.name}")

    # C. Quick Readme / User Guide for non-technical users
    readme_path = dist_dir / "README_USER_GUIDE.txt"
    readme_content = """================================================================================
                    INK2EXCEL — OFFLINE DESKTOP APPLICATION
================================================================================

Welcome to Ink2Excel!
Ink2Excel converts photos and scans of handwritten tables directly into clean,
formatted Microsoft Excel spreadsheets without requiring an internet connection.

--------------------------------------------------------------------------------
HOW TO RUN:
--------------------------------------------------------------------------------
Option 1: Double-click "Ink2Excel.exe" directly.
Option 2: Double-click "Create_Desktop_Shortcut.vbs" to add a shortcut to your
          Windows Desktop, then launch from your desktop.

--------------------------------------------------------------------------------
HOW TO USE:
--------------------------------------------------------------------------------
1. Upload or drag-and-drop a photo/scan of a handwritten table (PNG or JPG).
2. Click the green "Convert to Excel" button.
3. Ink2Excel will automatically:
   - Check document quality, alignment, and tilt.
   - Detect document titles, subtitles, and table borders.
   - Extract column headers and data rows.
   - Perform local offline handwriting recognition.
   - Correct OCR typos and validate dates/amounts.
4. Review your extracted spreadsheet in the side-by-side preview window.
   - Any uncertain cells are highlighted in soft yellow.
   - Click any cell to inspect the original handwriting crop and edit if needed.
5. Click "Save as Excel (.xlsx)". Your spreadsheet is saved directly to your
   "Documents/Ink2Excel" folder and opens automatically.

--------------------------------------------------------------------------------
REQUIREMENTS & OFFLINE PRIVACY:
--------------------------------------------------------------------------------
- Windows 10 or Windows 11 (64-bit).
- No internet connection is needed or used. All AI models run locally on your PC.
- No data is ever uploaded or sent over any network.

--------------------------------------------------------------------------------
TROUBLESHOOTING:
--------------------------------------------------------------------------------
Problem: The application alerts that "Local AI Model is Missing".
Solution: Ensure the "models_data" folder remains located in the same folder as
          "Ink2Excel.exe". Do not delete or rename "models_data".

Problem: The image is blurry or dark.
Solution: Take a clear photo in good room lighting. Ensure the phone camera is held
          steady and focused on the paper.

Problem: Where are my saved Excel files?
Solution: Open your "Documents" folder, then open the "Ink2Excel" folder.
          You can also click the "Open Saved Files Folder" button at the top
          right of the application window anytime.
================================================================================
"""
    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(readme_content)
    print(f"  Created: {readme_path.name}")


if __name__ == "__main__":
    success = build_application()
    sys.exit(0 if success else 1)
