"""Offline model loading and hardware device management for Ink2Excel."""

import os
from pathlib import Path
from typing import Tuple, Optional
import torch
from transformers import TrOCRProcessor, VisionEncoderDecoderModel

from ink2excel.utils.paths import get_models_dir
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()

DEFAULT_MODEL_NAME = "trocr-base-handwritten"


class ModelNotFoundError(FileNotFoundError):
    """Raised when offline model weights are missing from local disk."""
    pass


class ModelLoader:
    """Manages offline loading, caching, and execution device for TrOCR handwriting models."""

    _instance: Optional["ModelLoader"] = None
    _processor: Optional[TrOCRProcessor] = None
    _model: Optional[VisionEncoderDecoderModel] = None
    _device: Optional[torch.device] = None
    _loaded_model_name: Optional[str] = None

    def __init__(self, model_name: str = DEFAULT_MODEL_NAME, force_cpu: bool = False) -> None:
        self.model_name = model_name
        self.force_cpu = force_cpu
        self._device = self._detect_device(force_cpu)

    @classmethod
    def get_instance(cls, model_name: str = DEFAULT_MODEL_NAME, force_cpu: bool = False) -> "ModelLoader":
        """Singleton accessor to prevent loading multiple model instances in memory."""
        if cls._instance is None:
            cls._instance = cls(model_name=model_name, force_cpu=force_cpu)
        return cls._instance

    @staticmethod
    def _detect_device(force_cpu: bool = False) -> torch.device:
        """Detect available compute device (CUDA GPU if present and allowed, else CPU)."""
        if force_cpu:
            logger.info("Hardware execution device: CPU (forced)")
            device = torch.device("cpu")
        elif torch.cuda.is_available():
            device_name = torch.cuda.get_device_name(0)
            logger.info("Hardware execution device: CUDA GPU (%s)", device_name)
            device = torch.device("cuda:0")
        else:
            logger.info("Hardware execution device: CPU")
            device = torch.device("cpu")

        if device.type == "cpu":
            num_cores = os.cpu_count() or 4
            optimal_threads = min(4, num_cores)
            torch.set_num_threads(optimal_threads)
            logger.info("Configured PyTorch CPU threads: %d", optimal_threads)

        return device

    def get_local_model_path(self) -> Path:
        """Resolve the local directory where model weights must reside."""
        models_dir = get_models_dir()
        local_path = models_dir / self.model_name
        return local_path

    def is_model_installed(self) -> bool:
        """Verify whether required model files exist locally on disk."""
        local_path = self.get_local_model_path()
        if not local_path.is_dir():
            return False
        config_exists = (local_path / "config.json").exists()
        weights_exist = (local_path / "model.safetensors").exists() or (local_path / "pytorch_model.bin").exists()
        return config_exists and weights_exist

    def load(self) -> Tuple[TrOCRProcessor, VisionEncoderDecoderModel]:
        """
        Load TrOCRProcessor and VisionEncoderDecoderModel strictly from local disk.

        Enforces offline execution (local_files_only=True) to prevent any runtime
        network connections.

        Raises:
            ModelNotFoundError: If local model directory is missing or incomplete.
        """
        if self._processor is not None and self._model is not None and self._loaded_model_name == self.model_name:
            return self._processor, self._model

        local_path = self.get_local_model_path()

        if not self.is_model_installed():
            raise ModelNotFoundError(
                f"Local handwriting recognition model '{self.model_name}' was not found at:\n"
                f"{local_path}\n\n"
                f"Please ensure model weights are downloaded locally before starting the application."
            )

        logger.info("Loading offline model weights from: %s", local_path)

        # Enforce offline flags explicitly
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"

        try:
            processor = TrOCRProcessor.from_pretrained(
                str(local_path),
                local_files_only=True,
            )
            model = VisionEncoderDecoderModel.from_pretrained(
                str(local_path),
                local_files_only=True,
            )
            model.to(self._device)
            model.eval()

            # Enable decoder KV-caching for O(N) autoregressive token generation
            if hasattr(model.config, "use_cache"):
                model.config.use_cache = True
            if hasattr(model, "decoder") and hasattr(model.decoder.config, "use_cache"):
                model.decoder.config.use_cache = True
            if hasattr(model, "generation_config") and model.generation_config is not None:
                model.generation_config.use_cache = True
                if getattr(model.generation_config, "eos_token_id", None) is None:
                    model.generation_config.eos_token_id = 2
            if getattr(model.config, "eos_token_id", None) is None:
                model.config.eos_token_id = 2

            self._processor = processor
            self._model = model
            self._loaded_model_name = self.model_name

            logger.info(
                "Model '%s' successfully loaded into memory on device: %s",
                self.model_name,
                self._device,
            )
            return self._processor, self._model

        except Exception as exc:
            logger.error("Failed to load local model from %s: %s", local_path, exc)
            raise RuntimeError(
                f"An error occurred while loading the local model weights:\n{exc}"
            ) from exc

    @property
    def device(self) -> torch.device:
        if self._device is None:
            self._device = self._detect_device(self.force_cpu)
        return self._device
