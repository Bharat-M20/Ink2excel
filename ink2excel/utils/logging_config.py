"""Logging configuration for Ink2Excel."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from ink2excel.utils.paths import get_app_data_dir


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure rotating file logging and stream logging."""
    logger = logging.getLogger("ink2excel")
    if logger.handlers:
        return logger

    logger.setLevel(level)

    log_dir = get_app_data_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "ink2excel.log"

    formatter = logging.Formatter(
        "[%(asctime)s] [%(levelname)s] [%(name)s:%(funcName)s:%(lineno)d]: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # File handler with max 5MB and 3 backups
    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    logger.info("Logging initialized. Log file: %s", log_file)
    return logger
