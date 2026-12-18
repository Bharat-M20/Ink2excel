"""Ink2Excel package root."""

import os

# Ensure OpenMP runtime conflict prevention
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")

# Preload PySide6 before PyTorch on Windows to prevent DLL collision
try:
    import PySide6.QtCore  # noqa: F401
except ImportError:
    pass

__version__ = "0.1.0"
__app_name__ = "Ink2Excel"
