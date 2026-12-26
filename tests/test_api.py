from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import snapsplit.app as app_module
from snapsplit.model import model_status

client = TestClient(app_module.app)

ROOT = Path(__file__).resolve().parent.parent
CLEAN_RECEIPT = (
    '{"merchant": "Corner Shop", "currency": "$", '
    '"items": [{"name": "Milk", "qty": 1, "unit_price": 3.00, "line_total": 3.00}, '
    '{"name": "Bread", "qty": 2, "unit_price": 2.00, "line_total": 4.00}, '
    '{"name": "Eggs", "qty": 1, "unit_price": 4.50, "line_total": 4.50}], '
    '"subtotal": 11.50, "tax": 0.92, "tip": 0, "total": 12.42}'
)


def ready(monkeypatch):
    monkeypatch.setattr(app_module, "model_status", lambda: {"ready": True, "missing": [], "hint": ""})


def png_bytes():
    from io import BytesIO
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (2, 2), "white").save(buf, "PNG")
    return buf.getvalue()


def upload(name="receipt.png", data=None, content_type="image/png"):
    return {"image": (name, png_bytes() if data is None else data, content_type)}


def test_index_served():
    response = client.get("/")
    assert response.status_code == 200
    assert "SnapSplit" in response.text


def test_health_not_ready(monkeypatch):
    monkeypatch.setattr(app_module, "model_status", lambda: {"ready": False, "missing": ["model GGUF"], "hint": "run download_model"})
    response = client.get("/api/health")
    assert response.status_code == 503
    body = response.json()
    assert body["ready"] is False
    assert body["missing"] == ["model GGUF"]


def test_health_ready(monkeypatch):
    ready(monkeypatch)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["ready"] is True


def test_extract_ok(monkeypatch):
    ready(monkeypatch)
    raw = "Here:\n```json\n" + CLEAN_RECEIPT + "\n```"
    seen = {}

    def fake_extract(path):
        seen["suffix"] = Path(path).suffix
        return raw

    monkeypatch.setattr(app_module, "run_extraction", fake_extract)
    response = client.post("/api/extract", files=upload())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["receipt"]["merchant"] == "Corner Shop"
    assert body["receipt"]["total_cents"] == 1242
    assert body["issues"] == []
    assert body["raw_text"] == raw
    assert isinstance(body["elapsed_ms"], int) and body["elapsed_ms"] >= 0
    assert seen["suffix"] == ".png"


def test_extract_parse_failure(monkeypatch):
    ready(monkeypatch)
    monkeypatch.setattr(app_module, "run_extraction", lambda path: "I cannot read this receipt.")
    response = client.post("/api/extract", files=upload())
    assert response.status_code == 422
    body = response.json()
    assert body["error"] == "extraction_failed"
    assert body["raw_text"] == "I cannot read this receipt."


@pytest.mark.parametrize(
    "kwargs",
    [
        {},  # missing field
        {"files": upload(name="receipt.txt", content_type="text/plain")},
        {"files": upload(data=b"")},
        {"files": upload(content_type="image/jpeg", data=b"x" * (10 * 1024 * 1024 + 1))},
    ],
)
def test_extract_bad_upload(monkeypatch, kwargs):
    ready(monkeypatch)
    response = client.post("/api/extract", **kwargs)
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "bad_upload"


def test_extract_backend_missing(monkeypatch):
    monkeypatch.setattr(app_module, "model_status", lambda: {"ready": False, "missing": ["model GGUF"], "hint": "run download_model"})
    response = client.post("/api/extract", files=upload())
    assert response.status_code == 503
    assert response.json()["error"] == "model_unavailable"


def test_extract_model_error(monkeypatch):
    ready(monkeypatch)

    def boom(path):
        raise app_module.model.ModelError("exited with 1")

    monkeypatch.setattr(app_module, "run_extraction", boom)
    response = client.post("/api/extract", files=upload())
    assert response.status_code == 502
    assert response.json()["error"] == "model_error"


def test_split_ok():
    payload = {"people": ["A", "B", "C"], "items": [{"name": "Coffee", "line_total_cents": 1000}], "assignments": [[0, 1, 2]], "tax_cents": 0, "tip_cents": 0}
    response = client.post("/api/split", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert [p["total_cents"] for p in body["people"]] == [334, 333, 333]
    assert body["grand_total_cents"] == 1000


@pytest.mark.parametrize(
    "payload",
    [
        {"people": [], "items": [{"name": "Coffee", "line_total_cents": 1000}]},
        {"people": ["A"], "items": [{"name": "Coffee", "line_total_cents": -5}]},
        {"people": ["A"], "items": [{"name": "Coffee", "line_total_cents": "lots"}]},
        ["not", "an", "object"],
    ],
)
def test_split_invalid_request(payload):
    response = client.post("/api/split", json=payload)
    assert response.status_code == 422, response.text
    assert response.json()["error"] == "invalid_request"


def test_split_bad_json():
    response = client.post("/api/split", content=b"{not json", headers={"content-type": "application/json"})
    assert response.status_code == 422
    assert response.json()["error"] == "invalid_request"


@pytest.mark.skipif(
    not model_status()["ready"] or not (ROOT / "examples" / "receipt_clean.png").exists(),
    reason="real model files or example receipt not present",
)
def test_extract_with_real_model():
    response = client.post("/api/extract", files={"image": ("receipt_clean.png", (ROOT / "examples" / "receipt_clean.png").read_bytes(), "image/png")})
    assert response.status_code == 200, response.text
    assert response.json()["receipt"]["total_cents"] is not None


def test_extract_rejects_non_image_bytes_declared_as_png(monkeypatch):
    ready(monkeypatch)
    called = []
    monkeypatch.setattr(app_module, "run_extraction", lambda path: called.append(path) or CLEAN_RECEIPT)
    response = client.post("/api/extract", files=upload(data=b"this is plain text, not a png"))
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "bad_upload"
    assert called == []
