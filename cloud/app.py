"""Single-worker private Ink2Excel gateway. Never log images, tokens or transcripts."""
from collections import deque
import hmac
import io
import os
import re
import threading
import time

from flask import Flask, request
from PIL import Image
from werkzeug.exceptions import HTTPException
from vision import KEYS, transcribe

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
slots = threading.BoundedSemaphore(2)
budget_lock = threading.Lock()
calls = deque()
limit = int(os.getenv("SCANS_PER_HOUR", "30"))
if not 1 <= limit <= 10000:
    raise ValueError("Invalid SCANS_PER_HOUR")


def reserve():
    with budget_lock:
        now = time.monotonic()
        while calls and calls[0] <= now - 3600:
            calls.popleft()
        if len(calls) >= limit:
            return False
        calls.append(now)
        return True


def providers():
    return [name for name, var in KEYS.items() if os.getenv(var, "").strip()]


@app.before_request
def authenticate():
    if request.path == "/healthz":
        return None
    secret = os.getenv("INK2EXCEL_TOKEN", "")
    if not re.fullmatch("[a-f0-9]{64}", secret):
        return {"error": "setup_required"}, 503
    auth = request.headers.get("Authorization", "")
    if not hmac.compare_digest(auth.encode(), ("Bearer " + secret).encode()):
        return {"error": "unauthorized"}, 401


@app.after_request
def privacy(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.errorhandler(HTTPException)
def request_error(exc):
    return {"error": "invalid_request"}, exc.code


@app.get("/healthz")
def health():
    return {"status": "up"}


@app.get("/v1/providers")
def options():
    return {"providers": providers()}


def clean_jpeg(raw):
    with Image.open(io.BytesIO(raw), formats=["JPEG"]) as image:
        if min(image.size) < 8 or max(image.size) > 2000:
            raise ValueError
        clean = image.convert("RGB")
        clean.info.clear()
        out = io.BytesIO()
        clean.save(out, format="JPEG", quality=95, subsampling=0)
        return out.getvalue()


@app.post("/v1/scan/<provider>/<mode>")
def scan(provider, mode):
    if provider not in providers() or mode not in ("table", "notes"):
        return {"error": "unavailable"}, 400
    if request.mimetype != "image/jpeg":
        return {"error": "jpeg_required"}, 415
    if not slots.acquire(blocking=False):
        return {"error": "busy"}, 429
    try:
        try:
            jpeg = clean_jpeg(request.get_data(cache=False))
        except (OSError, ValueError, Image.DecompressionBombError):
            return {"error": "invalid_image"}, 400
        if not reserve():
            return {"error": "limit"}, 429
        try:
            return transcribe(provider, mode, jpeg)
        except Exception:
            # Never include a provider response, image, credential or prompt in diagnostics.
            return {"error": "recognition_failed"}, 502
    finally:
        slots.release()
