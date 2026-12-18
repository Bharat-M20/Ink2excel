"""Model download and offline setup manager for Ink2Excel."""

import os
import sys
import argparse
from pathlib import Path
from huggingface_hub import snapshot_download

from ink2excel.utils.paths import get_models_dir
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()

DEFAULT_MODEL_REPO = "microsoft/trocr-base-handwritten"
SMALL_MODEL_REPO = "microsoft/trocr-small-handwritten"

REQUIRED_FILES = [
    "config.json",
    "preprocessor_config.json",
]


def download_trocr_model(
    repo_id: str = DEFAULT_MODEL_REPO,
    target_dir: Path | None = None,
    force_download: bool = False,
) -> Path:
    """
    Download model weights from Hugging Face during setup/installation.
    Stores all weights, processor configs, and tokenizers locally so that
    runtime execution can operate 100% offline.

    Returns the Path to the local model folder.
    """
    if target_dir is None:
        target_dir = get_models_dir() / repo_id.split("/")[-1]

    target_dir.mkdir(parents=True, exist_ok=True)

    # Check if model files already exist
    is_downloaded = all((target_dir / req_f).exists() for req_f in REQUIRED_FILES)
    has_weights = (target_dir / "model.safetensors").exists() or (target_dir / "pytorch_model.bin").exists()

    if is_downloaded and has_weights and not force_download:
        logger.info("Model '%s' is already downloaded locally at: %s", repo_id, target_dir)
        return target_dir

    logger.info("Downloading '%s' to local directory: %s...", repo_id, target_dir)

    # Download snapshot with safetensors preferred
    # Temporarily remove offline env vars if active during setup download
    old_hf_offline = os.environ.pop("HF_HUB_OFFLINE", None)
    old_tf_offline = os.environ.pop("TRANSFORMERS_OFFLINE", None)

    try:
        snapshot_download(
            repo_id=repo_id,
            local_dir=str(target_dir),
            ignore_patterns=["*.msgpack", "*.h5", "*.ot", "*.git*"],
            resume_download=True,
        )
        logger.info("Successfully downloaded '%s' to %s", repo_id, target_dir)
    finally:
        if old_hf_offline is not None:
            os.environ["HF_HUB_OFFLINE"] = old_hf_offline
        if old_tf_offline is not None:
            os.environ["TRANSFORMERS_OFFLINE"] = old_tf_offline

    return target_dir


def is_model_available_locally(repo_name: str = "trocr-base-handwritten") -> bool:
    """Check if the local weights directory exists and has necessary files."""
    models_dir = get_models_dir()
    model_path = models_dir / repo_name
    if not model_path.exists():
        return False
    has_config = (model_path / "config.json").exists()
    has_weights = (model_path / "model.safetensors").exists() or (model_path / "pytorch_model.bin").exists()
    return has_config and has_weights


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download TrOCR handwriting models for offline use.")
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL_REPO,
        choices=[DEFAULT_MODEL_REPO, SMALL_MODEL_REPO],
        help=f"Model repository ID (default: {DEFAULT_MODEL_REPO})",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Force re-download even if files already exist locally.",
    )
    args = parser.parse_args()

    print(f"Starting setup download for: {args.model}")
    local_path = download_trocr_model(args.model, force_download=args.force)
    print(f"Setup complete. Model saved locally at:\n{local_path}")
