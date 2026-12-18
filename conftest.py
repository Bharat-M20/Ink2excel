"""Pytest configuration and global environment initialization."""

import os
import sys
from pathlib import Path

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Avoid OpenMP duplicate runtime conflict between Qt and PyTorch on Windows
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
# Force offscreen Qt platform for automated tests
os.environ["QT_QPA_PLATFORM"] = "offscreen"
# Enforce offline behavior
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
