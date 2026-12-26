import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TIMEOUT_SECONDS = 300

PROMPT = (
    "Read this receipt image and return only one JSON object, no prose. "
    "Use this exact shape: "
    '{"merchant": string, "currency": string, "items": [{"name": string, "qty": number, '
    '"unit_price": number, "line_total": number}], "subtotal": number, "tax": number, '
    '"tip": number, "total": number}. '
    "Write money as decimals like 12.50 (not cents). Include the currency symbol you see. "
    "Set tip to 0 when no tip or service charge is shown. Copy only what is printed; "
    "do not invent missing numbers, use null if truly absent."
)


class ModelError(RuntimeError):
    pass


def _setting(name, default):
    value = os.environ.get(name) or default
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def _llama_path():
    default_name = "llama-mtmd-cli.exe" if sys.platform == "win32" else "llama-mtmd-cli"
    path = _setting("SNAPSPLIT_LLAMA", f"models/bin/{default_name}")
    if "SNAPSPLIT_LLAMA" not in os.environ and not path.exists():
        found = shutil.which("llama-mtmd-cli")
        if found:
            return Path(found)
    return path


def _paths():
    model = _setting("SNAPSPLIT_MODEL", "models/VisionPsy2-850M-q4_k_m-imat.gguf")
    mmproj = _setting("SNAPSPLIT_MMPROJ", "models/mmproj-VisionPsy2-850M-q8.gguf")
    return _llama_path(), model, mmproj


def model_status():
    llama, model, mmproj = _paths()
    missing = [label for label, path in (("llama-mtmd-cli", llama), ("model GGUF", model), ("mmproj GGUF", mmproj)) if not path.exists()]
    if not missing:
        return {"ready": True, "missing": [], "hint": ""}
    hint = (
        "Missing: " + ", ".join(missing) + ". Run `python scripts/download_model.py` and "
        "extract the llama.cpp b11938 release into models/bin/ (see README)."
    )
    return {"ready": False, "missing": missing, "hint": hint}


def build_command(image_path):
    llama, model, mmproj = _paths()
    threads = os.environ.get("SNAPSPLIT_THREADS") or str(os.cpu_count() or 4)
    return [
        str(llama),
        "-m", str(model),
        "--mmproj", str(mmproj),
        "--image", str(image_path),
        "-p", PROMPT,
        "--jinja",
        "--chat-template-kwargs", '{"enable_thinking": false}',
        "--temp", "0",
        "-n", "512",
        "-t", threads,
    ]


def extract_text(image_path):
    cmd = build_command(image_path)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise ModelError(f"model timed out after {TIMEOUT_SECONDS}s") from exc
    except OSError as exc:
        raise ModelError(f"could not start llama-mtmd-cli: {exc}") from exc
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()[-400:]
        raise ModelError(f"llama-mtmd-cli exited with {result.returncode}: {detail}")
    return result.stdout
