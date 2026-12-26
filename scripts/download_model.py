"""Download the two VisionPsy2-850M GGUF files into models/ with resume support."""

import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"
BASE = "https://huggingface.co/qvac/VisionPsy2-850M-GGUF/resolve/main/"

# (filename, minimum plausible size in bytes)
FILES = [
    ("VisionPsy2-850M-q4_k_m-imat.gguf", 400_000_000),
    ("mmproj-VisionPsy2-850M-q8.gguf", 90_000_000),
]


def download(name, min_size):
    target = MODELS / name
    if target.exists() and target.stat().st_size >= min_size:
        print(f"{name}: already downloaded ({target.stat().st_size:,} bytes)")
        return
    part = target.with_suffix(target.suffix + ".part")
    existing = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={existing}-"} if existing else {}
    request = urllib.request.Request(BASE + name, headers=headers)
    try:
        response = urllib.request.urlopen(request, timeout=120)
    except urllib.error.HTTPError as exc:
        if exc.code == 416 and existing:
            part.replace(target)
            return
        raise
    if existing and response.status != 206:
        existing = 0
    mode = "ab" if existing else "wb"
    next_report = existing + 10_000_000
    total = existing + int(response.headers.get("Content-Length") or 0)
    with open(part, mode) as out:
        while True:
            chunk = response.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            existing += len(chunk)
            if existing >= next_report:
                pct = f" ({existing * 100 // total}%)" if total else ""
                print(f"{name}: {existing / 1_000_000:.0f} MB{pct}", flush=True)
                next_report += 10_000_000
    size = part.stat().st_size
    if size < min_size:
        raise SystemExit(f"{name}: downloaded only {size:,} bytes, expected at least {min_size:,}; rerun to resume")
    part.replace(target)
    print(f"{name}: done ({size:,} bytes)", flush=True)


def main():
    MODELS.mkdir(exist_ok=True)
    for name, min_size in FILES:
        start = time.time()
        download(name, min_size)
        print(f"{name}: finished in {time.time() - start:.0f}s", flush=True)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("interrupted; rerun to resume")
