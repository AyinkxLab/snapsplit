import tempfile
import time
import warnings
from io import BytesIO
from pathlib import Path

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image, UnidentifiedImageError

from . import model
from .model import model_status
from .receipt import parse_receipt
from .split import SplitError, split_bill
from .validate import validate_receipt

STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_TYPES = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}


def run_extraction(image_path):
    return model.extract_text(image_path)


def _error(status_code, code, message, **extra):
    body = {"error": code, "message": message}
    body.update(extra)
    return JSONResponse(status_code=status_code, content=body)


async def _read_bounded(upload):
    chunks = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _save_as_png(data, path):
    """Decode with Pillow and re-encode to PNG so only real images reach the model."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as img:
                if (img.format or "").upper() not in IMAGE_FORMATS:
                    raise ValueError("unsupported image format")
                img.load()
                rgb = img.convert("RGB")
            rgb.save(path, format="PNG")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return False
    return True


def create_app():
    app = FastAPI(title="SnapSplit")
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/health")
    def health():
        status = model_status()
        return JSONResponse(status_code=200 if status["ready"] else 503, content=status)

    @app.post("/api/extract")
    async def extract(image: UploadFile | None = File(None)):
        status = model_status()
        if not status["ready"]:
            return _error(503, "model_unavailable", status.get("hint") or "Model files are missing.")
        if image is None or not image.filename:
            return _error(400, "bad_upload", "Attach an image file in the 'image' field.")
        if (image.content_type or "").lower() not in ALLOWED_TYPES:
            return _error(400, "bad_upload", "Upload a JPEG, PNG or WebP image.")
        data = await _read_bounded(image)
        if data is None:
            return _error(400, "bad_upload", "The image is larger than 10 MB.")
        if not data:
            return _error(400, "bad_upload", "The uploaded file is empty.")

        started = time.perf_counter()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "receipt.png"
            if not _save_as_png(data, path):
                return _error(400, "bad_upload", "The uploaded file is not a readable JPEG, PNG or WebP image.")
            try:
                raw = run_extraction(str(path))
            except model.ModelError as exc:
                return _error(502, "model_error", str(exc))
        try:
            receipt = parse_receipt(raw)
        except ValueError as exc:
            return _error(422, "extraction_failed", str(exc), raw_text=raw)
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return {
            "receipt": receipt,
            "issues": validate_receipt(receipt),
            "raw_text": raw,
            "elapsed_ms": elapsed_ms,
        }

    @app.post("/api/split")
    async def split(request: Request):
        try:
            data = await request.json()
        except Exception:
            return _error(422, "invalid_request", "Request body must be valid JSON.")
        if not isinstance(data, dict):
            return _error(422, "invalid_request", "Request body must be a JSON object.")
        try:
            result = split_bill(
                data.get("people"),
                data.get("items"),
                data.get("assignments"),
                data.get("tax_cents", 0),
                data.get("tip_cents", 0),
            )
        except SplitError as exc:
            return _error(422, "invalid_request", str(exc))
        return result

    return app


app = create_app()
