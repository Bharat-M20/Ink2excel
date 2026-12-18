"""Offline English PP-OCRv5 recognizer shared with the native Android app."""

from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

MODEL_PATH = Path(__file__).resolve().parents[1] / "resources" / "ocr" / "english.onnx"


@lru_cache(maxsize=1)
def load_english_model():
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(MODEL_PATH), options, providers=["CPUExecutionProvider"])
    alphabet = [""] + session.get_modelmeta().custom_metadata_map["character"].splitlines() + [" "]
    if len(alphabet) != session.get_outputs()[0].shape[-1]:
        raise ValueError("OCR alphabet does not match the bundled model")
    return session, alphabet


def read_line(image):
    """Keep aspect ratio and pad on the right as in PP-OCR's recognition transform."""
    if hasattr(image, "convert"):
        image = image.convert("RGB")
    pixels = np.asarray(image)
    height, width = pixels.shape[:2]
    scaled_width = max(1, min(960, round(width * 48 / height)))
    resized = cv2.resize(pixels, (scaled_width, 48))
    if resized.ndim == 3:
        resized = resized[:, :, :3].transpose(2, 0, 1)
    tensor = np.zeros((1, 3, 48, max(320, scaled_width)), dtype=np.float32)
    tensor[0, :, :, :scaled_width] = resized.astype(np.float32) / 127.5 - 1
    session, alphabet = load_english_model()
    scores = session.run(None, {session.get_inputs()[0].name: tensor})[0][0]

    # CTC repeats separated by blank represent distinct letters, as in "book".
    ids = scores.argmax(axis=1)
    indices = np.flatnonzero((ids != 0) & (ids != np.r_[-1, ids[:-1]]))
    if not len(indices):
        return "", 0.0, True
    text = "".join(alphabet[ids[i]] for i in indices).strip()
    probabilities = scores[indices, ids[indices]]
    confidence = float(probabilities.mean())
    return text, confidence, not text or confidence < 0.90 or probabilities.min() < 0.65


def read_handwriting(image):
    """Read long lines in short groups of words without shrinking the entire sentence."""
    gray = np.asarray(image.convert("L") if hasattr(image, "convert") else image)
    if gray.ndim == 3:
        gray = cv2.cvtColor(gray, cv2.COLOR_RGB2GRAY)
    height, width = gray.shape
    if width <= 7 * height:
        return read_line(image)

    mask = gray < min(180, np.median(gray) - 30)
    columns = np.flatnonzero(mask.sum(axis=0) >= 2)
    start = 0
    predictions = []
    while start < width:
        end = width
        if width - start > 7 * height:
            gaps = [(b - a, (a + b) // 2) for a, b in zip(columns, columns[1:])
                    if start + 3 * height < a < start + 7 * height and b - a >= 2]
            if gaps:
                end = max(gaps)[1]
            else:
                # Never split a continuous word or identifier at an arbitrary pixel.
                end = width
        x, y, w, h = cv2.boundingRect(mask[:, start:end].astype(np.uint8))
        if h:
            part = gray[y:y+h, start+x:start+x+w]
            pad = max(2, int(h * .12))
            predictions.append(read_line(np.pad(part, pad, constant_values=255)))
        start = end
    if not predictions:
        return read_line(image)
    return (" ".join(t for t, _, _ in predictions if t),
            min(score for _, score, _ in predictions),
            len(predictions) > 1 or any(review for _, _, review in predictions))
