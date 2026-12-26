import sys

import pytest

from snapsplit import model


def test_command_flags(monkeypatch, tmp_path):
    monkeypatch.setenv("SNAPSPLIT_LLAMA", str(tmp_path / "llama.exe"))
    monkeypatch.setenv("SNAPSPLIT_MODEL", str(tmp_path / "model.gguf"))
    monkeypatch.setenv("SNAPSPLIT_MMPROJ", str(tmp_path / "mmproj.gguf"))
    monkeypatch.setenv("SNAPSPLIT_THREADS", "4")
    cmd = model.build_command("receipt.png")
    assert cmd[0] == str(tmp_path / "llama.exe")
    for flag in ("-m", "--mmproj", "--image", "-p", "--temp", "--jinja", "-n", "-t"):
        assert flag in cmd
    # b11938 llama-mtmd-cli rejects --chat-template-kwargs; the bundled template emits no thinking block.
    assert "--chat-template-kwargs" not in cmd
    assert cmd[cmd.index("-m") + 1] == str(tmp_path / "model.gguf")
    assert cmd[cmd.index("--mmproj") + 1] == str(tmp_path / "mmproj.gguf")
    assert cmd[cmd.index("--image") + 1] == "receipt.png"
    assert cmd[cmd.index("-p") + 1] == model.PROMPT
    assert cmd[cmd.index("--temp") + 1] == "0"
    assert cmd[cmd.index("-t") + 1] == "4"


def test_status_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("SNAPSPLIT_LLAMA", str(tmp_path / "nope.exe"))
    monkeypatch.setenv("SNAPSPLIT_MODEL", str(tmp_path / "nope.gguf"))
    monkeypatch.setenv("SNAPSPLIT_MMPROJ", str(tmp_path / "nope-mmproj.gguf"))
    status = model.model_status()
    assert status["ready"] is False
    assert len(status["missing"]) == 3
    assert "download_model" in status["hint"]


def test_status_ready(monkeypatch, tmp_path):
    for name in ("llama.exe", "model.gguf", "mmproj.gguf"):
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setenv("SNAPSPLIT_LLAMA", str(tmp_path / "llama.exe"))
    monkeypatch.setenv("SNAPSPLIT_MODEL", str(tmp_path / "model.gguf"))
    monkeypatch.setenv("SNAPSPLIT_MMPROJ", str(tmp_path / "mmproj.gguf"))
    status = model.model_status()
    assert status == {"ready": True, "missing": [], "hint": ""}


def test_prompt_mentions_schema_fields():
    for word in ("merchant", "currency", "items", "unit_price", "line_total", "subtotal", "tax", "tip", "total", "JSON"):
        assert word in model.PROMPT


def test_extract_text_runs_subprocess(monkeypatch, tmp_path):
    fake = tmp_path / "fake_llama.py"
    fake.write_text("import sys; print('{\"merchant\": \"X\"}')", encoding="utf-8")
    monkeypatch.setenv("SNAPSPLIT_LLAMA", sys.executable)
    monkeypatch.setattr(model, "build_command", lambda image_path: [sys.executable, str(fake)])
    assert model.extract_text("ignored.png").strip() == '{"merchant": "X"}'


def test_extract_text_nonzero_raises(monkeypatch, tmp_path):
    fake = tmp_path / "fail_llama.py"
    fake.write_text("import sys; sys.stderr.write('boom'); sys.exit(3)", encoding="utf-8")
    monkeypatch.setattr(model, "build_command", lambda image_path: [sys.executable, str(fake)])
    with pytest.raises(model.ModelError):
        model.extract_text("ignored.png")


def test_extract_text_timeout_raises(monkeypatch, tmp_path):
    fake = tmp_path / "slow_llama.py"
    fake.write_text("import time; time.sleep(5)", encoding="utf-8")
    monkeypatch.setattr(model, "build_command", lambda image_path: [sys.executable, str(fake)])
    monkeypatch.setattr(model, "TIMEOUT_SECONDS", 1)
    with pytest.raises(model.ModelError):
        model.extract_text("ignored.png")
