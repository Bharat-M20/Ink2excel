"""Reusable handwriting recognition service using bundled PP-OCRv5 or an explicitly supplied TrOCR loader."""

from dataclasses import dataclass
from typing import List, Optional, Union, Tuple, Any, TYPE_CHECKING

import numpy as np
from PIL import Image

from ink2excel.models.english_ocr import MODEL_PATH, read_handwriting

if TYPE_CHECKING:
    from ink2excel.models.model_loader import ModelLoader
from ink2excel.utils.logging_config import setup_logging

logger = setup_logging()

# Blank cell detection threshold
MIN_INK_VARIANCE_THRESHOLD = 15.0
MIN_INK_PIXEL_RATIO = 0.005  # At least 0.5% dark pixels to be considered containing text


@dataclass
class RecognitionResult:
    """Result of handwriting recognition on a cropped image."""
    text: str
    confidence: float          # Confidence score from 0.0 to 1.0
    is_empty: bool             # True if image crop contains no ink strokes
    is_uncertain: bool         # True if confidence is below acceptance threshold
    raw_text: str              # Unfiltered prediction


def is_crop_blank(crop: Union[np.ndarray, Image.Image]) -> bool:
    """
    Check if a cropped cell image is effectively blank (no handwriting strokes).
    Saves inference time by skipping empty table cells.
    """
    if isinstance(crop, Image.Image):
        arr = np.array(crop.convert("L"))
    elif isinstance(crop, np.ndarray):
        if crop.ndim == 3:
            arr = np.mean(crop, axis=2).astype(np.uint8)
        else:
            arr = crop
    else:
        return True

    if arr.size == 0 or arr.shape[0] < 5 or arr.shape[1] < 5:
        return True

    # 1. Variance check
    variance = float(np.var(arr))
    if variance < MIN_INK_VARIANCE_THRESHOLD:
        return True

    # 2. Percentage of dark ink pixels (relative to local median background)
    background_val = float(np.median(arr))
    if background_val < 50:
        dark_pixels = int(np.sum(arr > background_val + 30))
    else:
        dark_pixels = int(np.sum(arr < background_val - 35))

    # If there are practically no dark pixels, the cell is empty
    if dark_pixels < 45:
        return True

    dark_ratio = float(dark_pixels) / float(arr.size)
    if dark_ratio < 0.0012:
        return True

    return False


import re

def clean_recognized_text(text: str) -> str:
    """Clean common model artifacts, leading/trailing whitespace, and special tokens."""
    if not text:
        return ""
    # Strip common decoding artifacts
    cleaned = text.strip()
    cleaned = cleaned.replace("<s>", "").replace("</s>", "").replace("<pad>", "")
    cleaned = " ".join(cleaned.split())

    # Clean spurious trailing dots or commas often emitted by TrOCR on standalone words
    if cleaned.endswith((".", ",")) and not re.search(r"\d+\.\d+$", cleaned):
        cleaned = cleaned[:-1].strip()

    # Filter out repetitive character hallucinations (e.g. "0 0 0 0 0 0 0 0" or "- - - -")
    if re.fullmatch(r"([0-9\.\-_])(\s+\1){3,}", cleaned):
        return ""

    # Normalize spaced digits: e.g. "98 765" -> "98765" when there are no words
    if re.fullmatch(r"\d{1,4}(\s+\d{2,4})+", cleaned):
        cleaned = cleaned.replace(" ", "")

    # Normalize spaced dates: e.g. "12 / 04 / 2026" -> "12/04/2026"
    cleaned = re.sub(r"(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", r"\1/\2/\3", cleaned)
    cleaned = re.sub(r"(\d+)\s*-\s*(\d+)\s*-\s*(\d+)", r"\1-\2-\3", cleaned)

    # Normalize space inside decimals: e.g. "32. 208" -> "32.208"
    cleaned = re.sub(r"(\d+)\.\s+(\d+)", r"\1.\2", cleaned)

    # Normalize currency: e.g. "$ 45.00" -> "$45.00"
    cleaned = re.sub(r"([$€£₹¥])\s+(\d)", r"\1\2", cleaned)

    return cleaned


class HandwritingRecognitionService:
    """
    High-level, thread-safe service for handwriting recognition on image crops.
    Defaults to the packaged English recognizer. Pass a ModelLoader to use TrOCR.
    """

    _shared_processor: Optional[Any] = None
    _shared_model: Optional[Any] = None

    def __init__(
        self,
        model_loader: Optional["ModelLoader"] = None,
        confidence_threshold: float = 0.70,
    ) -> None:
        self.loader = model_loader
        self.confidence_threshold = confidence_threshold
        self._processor = HandwritingRecognitionService._shared_processor
        self._model = HandwritingRecognitionService._shared_model

    @property
    def is_ready(self) -> bool:
        """Return True if offline model weights are installed and available."""
        return MODEL_PATH.is_file() if self.loader is None else self.loader.is_model_installed()

    def _ensure_loaded(self) -> None:
        """Lazily load local model weights once and cache across all service instances."""
        if (
            HandwritingRecognitionService._shared_processor is None
            or HandwritingRecognitionService._shared_model is None
        ):
            proc, mod = self.loader.load()
            HandwritingRecognitionService._shared_processor = proc
            HandwritingRecognitionService._shared_model = mod
        self._processor = HandwritingRecognitionService._shared_processor
        self._model = HandwritingRecognitionService._shared_model

    def recognize_crop(
        self,
        image_crop: Union[np.ndarray, Image.Image],
    ) -> RecognitionResult:
        """
        Recognize handwritten text in a single cropped image cell/line.

        Args:
            image_crop: RGB NumPy array or PIL Image of the cropped region.

        Returns:
            RecognitionResult with recognized text and confidence score.
        """
        # 1. Early blank detection
        if is_crop_blank(image_crop):
            return RecognitionResult(
                text="",
                confidence=1.0,
                is_empty=True,
                is_uncertain=False,
                raw_text="",
            )

        if self.loader is None:
            text, confidence, review = read_handwriting(image_crop)
            return RecognitionResult(text, round(confidence, 3), False,
                                     bool(review or confidence < self.confidence_threshold), text)

        import torch
        # 2. Ensure model is loaded
        try:
            self._ensure_loaded()
        except Exception as exc:
            logger.error("Model loading error during recognition: %s", exc)
            return RecognitionResult(
                text="",
                confidence=0.0,
                is_empty=False,
                is_uncertain=True,
                raw_text=f"[Error: Model failed to load - {exc}]",
            )

        # 3. Format input to PIL RGB
        if isinstance(image_crop, np.ndarray):
            if image_crop.ndim == 2:
                pil_img = Image.fromarray(image_crop).convert("RGB")
            elif image_crop.shape[2] == 4:
                pil_img = Image.fromarray(image_crop).convert("RGB")
            else:
                pil_img = Image.fromarray(image_crop)
        else:
            pil_img = image_crop.convert("RGB")

        # 4. Local Model Inference
        try:
            pixel_values = self._processor(pil_img, return_tensors="pt").pixel_values
            pixel_values = pixel_values.to(self.loader.device)

            with torch.inference_mode():
                outputs = self._model.generate(
                    pixel_values,
                    max_new_tokens=48,
                    num_beams=1,
                    use_cache=True,
                    return_dict_in_generate=True,
                    output_scores=True,
                )

            sequences = outputs.sequences
            raw_text = self._processor.batch_decode(sequences, skip_special_tokens=True)[0]
            cleaned_text = clean_recognized_text(raw_text)

            # 5. Compute generation confidence from token scores
            scores = self._calculate_batch_scores(outputs, [cleaned_text])
            confidence, is_uncertain = scores[0]

            return RecognitionResult(
                text=cleaned_text,
                confidence=confidence,
                is_empty=False,
                is_uncertain=is_uncertain,
                raw_text=raw_text,
            )

        except Exception as exc:
            logger.error("Inference failure on crop: %s", exc)
            return RecognitionResult(
                text="",
                confidence=0.0,
                is_empty=False,
                is_uncertain=True,
                raw_text=f"[Recognition Error: {exc}]",
            )

    def _calculate_batch_scores(
        self,
        outputs,
        decoded_texts: List[str],
    ) -> List[Tuple[float, bool]]:
        """Compute exact confidence and uncertainty flag for each sequence in batch outputs."""
        import torch
        batch_size = outputs.sequences.shape[0]
        results = []

        if not hasattr(outputs, "scores") or not outputs.scores:
            for txt in decoded_texts:
                results.append((0.85, len(txt) == 0))
            return results

        # Stack scores across generation steps: (L, B, vocab_size) -> (B, L, vocab_size)
        stacked_scores = torch.stack(outputs.scores, dim=1)
        probs = torch.softmax(stacked_scores, dim=-1)
        max_probs = torch.max(probs, dim=-1).values  # shape: (B, L)

        eos_id = getattr(self._model.config, "eos_token_id", 2)
        pad_id = getattr(self._model.config, "pad_token_id", 1)

        for b in range(batch_size):
            cleaned_text = decoded_texts[b]
            seq = outputs.sequences[b]
            gen_tokens = seq[1:]  # Skip decoder start token

            item_probs = []
            for t, tok in enumerate(gen_tokens):
                if t >= max_probs.shape[1]:
                    break
                item_probs.append(float(max_probs[b, t].item()))
                if tok.item() in (eos_id, pad_id):
                    break

            if item_probs:
                conf = float(np.mean(item_probs))
                eval_probs = item_probs[:-1] if len(item_probs) > 1 else item_probs
                min_prob = float(np.min(eval_probs))
            else:
                conf = 1.0
                min_prob = 1.0

            is_uncertain = (
                conf < self.confidence_threshold
                or min_prob < 0.40
                or len(cleaned_text) == 0
            )
            results.append((round(conf, 3), is_uncertain))

        return results

    def recognize_crops_batch(
        self,
        crops: List[Union[np.ndarray, Image.Image]],
        batch_size: int = 4,
    ) -> List[RecognitionResult]:
        """
        Recognize handwritten text across a batch of cropped images.
        Automatically filters out empty cells to maximize speed on CPU.
        """
        if self.loader is None:
            return [self.recognize_crop(crop) for crop in crops]

        import torch
        results: List[Optional[RecognitionResult]] = [None] * len(crops)
        non_empty_indices = []
        non_empty_images = []

        for idx, crop in enumerate(crops):
            if is_crop_blank(crop):
                results[idx] = RecognitionResult(
                    text="",
                    confidence=1.0,
                    is_empty=True,
                    is_uncertain=False,
                    raw_text="",
                )
            else:
                non_empty_indices.append(idx)
                if isinstance(crop, np.ndarray):
                    if crop.ndim == 2:
                        pil_img = Image.fromarray(crop).convert("RGB")
                    elif crop.shape[2] == 4:
                        pil_img = Image.fromarray(crop).convert("RGB")
                    else:
                        pil_img = Image.fromarray(crop)
                else:
                    pil_img = crop.convert("RGB")
                non_empty_images.append(pil_img)

        if not non_empty_images:
            return [r for r in results if r is not None]

        self._ensure_loaded()

        # Process in batches
        for i in range(0, len(non_empty_images), batch_size):
            batch_slice = non_empty_images[i : i + batch_size]
            indices_slice = non_empty_indices[i : i + batch_size]

            try:
                pixel_values = self._processor(batch_slice, return_tensors="pt").pixel_values
                pixel_values = pixel_values.to(self.loader.device)

                with torch.inference_mode():
                    outputs = self._model.generate(
                        pixel_values,
                        max_new_tokens=48,
                        num_beams=1,
                        use_cache=True,
                        return_dict_in_generate=True,
                        output_scores=True,
                    )

                decoded_texts = self._processor.batch_decode(outputs.sequences, skip_special_tokens=True)
                cleaned_texts = [clean_recognized_text(raw) for raw in decoded_texts]
                scores = self._calculate_batch_scores(outputs, cleaned_texts)

                for b_idx, (orig_idx, raw_txt, cleaned, (conf, uncertain)) in enumerate(
                    zip(indices_slice, decoded_texts, cleaned_texts, scores)
                ):
                    results[orig_idx] = RecognitionResult(
                        text=cleaned,
                        confidence=conf,
                        is_empty=False,
                        is_uncertain=uncertain,
                        raw_text=raw_txt,
                    )

            except Exception as exc:
                logger.error("Batch inference error: %s", exc)
                for orig_idx in indices_slice:
                    results[orig_idx] = RecognitionResult(
                        text="",
                        confidence=0.0,
                        is_empty=False,
                        is_uncertain=True,
                        raw_text=f"[Batch Error: {exc}]",
                    )

        return [r for r in results if r is not None]
