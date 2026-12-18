"""Path management utilities for Ink2Excel."""

import os
import sys
from pathlib import Path
from typing import Optional


def get_app_root() -> Path:
    """Return the root directory of the application."""
    if getattr(sys, "frozen", False):
        # Running in a PyInstaller bundle
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent.parent


def get_user_downloads_dir() -> Path:
    """Return the user's standard Downloads directory cross-platform."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes, windll, c_wchar_p, byref
            class GUID(ctypes.Structure):
                _fields_ = [
                    ("Data1", ctypes.c_ulong),
                    ("Data2", ctypes.c_ushort),
                    ("Data3", ctypes.c_ushort),
                    ("Data4", ctypes.c_ubyte * 8),
                ]
            FOLDERID_Downloads = GUID(
                0x374DE290, 0x123F, 0x4565,
                (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B)
            )
            path_ptr = c_wchar_p()
            if windll.shell32.SHGetKnownFolderPath(byref(FOLDERID_Downloads), 0, None, byref(path_ptr)) == 0:
                p = Path(path_ptr.value)
                if p.exists():
                    return p
        except Exception:
            pass
    downloads = Path.home() / "Downloads"
    if downloads.exists():
        return downloads
    return Path.home()


def get_user_documents_dir() -> Path:
    """Return the user's standard Documents directory cross-platform."""
    if sys.platform == "win32":
        import ctypes.wintypes

        # CSIDL_PERSONAL = 5 represents the "My Documents" folder
        buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)
        docs_path = Path(buf.value)
        if docs_path.exists():
            return docs_path
    return Path.home() / "Documents"


def is_dir_writable(path: Path) -> bool:
    """Test if a directory is actually writable by writing and deleting a temporary probe."""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / f".probe_{os.getpid()}.tmp"
        probe.write_text("writable", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


def get_default_output_dir() -> Path:
    """
    Return and ensure the default output directory: user's Downloads directory.
    Guarantees the directory is writable, falling back to safe locations if permissions are restricted.
    """
    primary = get_user_downloads_dir()
    if is_dir_writable(primary):
        return primary

    # Fallback 1: User Documents directory
    docs_dir = get_user_documents_dir() / "Ink2Excel"
    if is_dir_writable(docs_dir):
        return docs_dir

    # Fallback 2: User home directory / Ink2Excel
    home_dir = Path.home() / "Ink2Excel"
    if is_dir_writable(home_dir):
        return home_dir

    # Fallback 3: AppData directory / Exports
    app_data = get_app_data_dir() / "Exports"
    if is_dir_writable(app_data):
        return app_data

    return primary


def get_app_data_dir() -> Path:
    """Return the application data directory for logs and models."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path.home() / ".local" / "share"
    app_data = base / "Ink2Excel"
    app_data.mkdir(parents=True, exist_ok=True)
    return app_data


def get_project_root() -> Path:
    """Return the workspace/project root directory."""
    return Path(__file__).resolve().parent.parent.parent


def get_icon_path() -> Optional[Path]:
    """Return the application icon path if available."""
    candidates = [
        get_app_root() / "ink2excel" / "resources" / "icon.ico",
        get_app_root() / "ink2excel" / "resources" / "icon.png",
        get_app_root() / "resources" / "icon.ico",
        get_app_root() / "resources" / "icon.png",
        get_project_root() / "ink2excel" / "resources" / "icon.ico",
        get_project_root() / "ink2excel" / "resources" / "icon.png",
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def get_models_dir() -> Path:
    """Return the local models storage directory."""
    candidates = []

    # 1. Next to the running executable (for standalone distribution)
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "models_data")
        candidates.append(get_app_root() / "models_data")

    # 2. In user AppData (e.g. %LOCALAPPDATA%/Ink2Excel/models_data)
    candidates.append(get_app_data_dir() / "models_data")

    # 3. In project workspace root
    candidates.append(get_project_root() / "models_data")

    # Return the first candidate where trocr-base-handwritten model exists
    for cand in candidates:
        if (cand / "trocr-base-handwritten" / "config.json").exists():
            return cand

    # Otherwise return the first candidate that exists
    for cand in candidates:
        if cand.exists():
            return cand

    # Default to candidate next to exe if frozen, else project root
    if getattr(sys, "frozen", False):
        default_dir = Path(sys.executable).resolve().parent / "models_data"
    else:
        default_dir = get_project_root() / "models_data"
    default_dir.mkdir(parents=True, exist_ok=True)
    return default_dir
