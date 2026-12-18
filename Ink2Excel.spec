# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller Specification for Ink2Excel Windows Desktop Application."""

import os
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

block_cipher = None
PROJECT_ROOT = Path(SPECPATH).resolve()

# Collect required data files
datas = [
    (str(PROJECT_ROOT / "ink2excel" / "resources"), "ink2excel/resources"),
]

# The desktop application runs the packaged ONNX model offline.
hidden_imports = [
    "onnxruntime",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "PIL.ImageEnhance",
    "PIL.ImageFilter",
    "cv2",
    "openpyxl",
    "openpyxl.styles",
    "openpyxl.styles.fonts",
    "openpyxl.styles.fills",
    "openpyxl.styles.borders",
    "openpyxl.styles.alignment",
    "openpyxl.utils",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "qrcode",
    "qrcode.image",
    "qrcode.image.pil",
    "http.server",
]

# Additional hidden imports from subpackages
hidden_imports.extend(collect_submodules("ink2excel"))

# Exclude unnecessary dev packages to optimize package size
excludes = [
    "torch", "torchvision", "transformers", "huggingface_hub",
    "pytest",
    "_pytest",
    "IPython",
    "jupyter",
    "notebook",
    "tkinter",
    "matplotlib",
    "tornado",
]

a = Analysis(
    [str(PROJECT_ROOT / "run.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hidden_imports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Ink2Excel",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # Prevent black console window from appearing for end users
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(PROJECT_ROOT / "ink2excel" / "resources" / "icon.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Ink2Excel",
)
