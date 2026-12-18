"""Application entry point and lifecycle manager."""

import os
import sys
import traceback
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtGui import QIcon
from PySide6.QtCore import Qt

from ink2excel.ui.main_window import MainWindow
from ink2excel.utils.logging_config import setup_logging
from ink2excel.utils.paths import get_default_output_dir, get_icon_path


def setup_offline_environment() -> None:
    """Ensure environment variables block accidental online calls from ML libraries."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    # Prevent OpenMP duplicate runtime conflicts between Qt and PyTorch on Windows
    os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"
    # Ensure output dir exists on startup
    get_default_output_dir()


def install_exception_handler(logger) -> None:
    """Catch uncaught exceptions and display a user-friendly message."""
    def excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return

        error_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        logger.critical("Uncaught exception: %s", error_msg)

        # Show a friendly dialog if Qt application is running
        if QApplication.instance():
            QMessageBox.critical(
                None,
                "Unexpected Error",
                f"An unexpected problem occurred:\n\n{exc_value}\n\n"
                "Details have been saved to the log file.",
            )

    sys.excepthook = excepthook


def create_application() -> QApplication:
    """Create and configure the QApplication instance."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv)
    app.setApplicationName("Ink2Excel")
    app.setOrganizationName("Ink2Excel")
    app.setApplicationDisplayName("Ink2Excel — Offline Handwriting to Excel")

    icon_p = get_icon_path()
    if icon_p:
        app.setWindowIcon(QIcon(str(icon_p)))

    return app


def main() -> int:
    """Run the Ink2Excel application (Desktop GUI or Android Mobile Server)."""
    logger = setup_logging()
    setup_offline_environment()

    # CLI option for Android mobile server
    if "--mobile" in sys.argv or "--server" in sys.argv:
        import time
        from ink2excel.server.mobile_server import start_mobile_server, get_local_ip
        port = 8080
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                try:
                    port = int(sys.argv[i + 1])
                except ValueError:
                    pass
        srv, url = start_mobile_server(port=port)
        print("\n=======================================================")
        print("  📱 Ink2Excel Mobile Server for Android")
        print(f"  URL: {url}")
        print("  1. Connect your Android phone to the same Wi-Fi")
        print(f"  2. Open {url} on your Android phone's browser")
        print("  3. Tap 'Take Photo (Camera)' to scan your table directly")
        print("  4. Converted Excel saves to your phone's Downloads")
        print("  Press Ctrl+C to stop server")
        print("=======================================================\n")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            srv.stop()
            print("\nServer stopped.")
        return 0

    logger.info("Starting Ink2Excel Desktop...")
    install_exception_handler(logger)

    app = create_application()
    window = MainWindow()
    window.show()

    logger.info("MainWindow displayed. Entering Qt event loop.")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
