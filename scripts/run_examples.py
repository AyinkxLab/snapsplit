"""Run the bundled example receipts through a running SnapSplit server."""

import json
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
BASE = "http://127.0.0.1:8000"


def wait_for_health(client, seconds=60):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            if client.get(f"{BASE}/api/health").status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise SystemExit("SnapSplit server is not ready at http://127.0.0.1:8000")


def main():
    names = sys.argv[1:] or ["receipt_clean", "receipt_blurry", "receipt_confusing"]
    with httpx.Client(timeout=300) as client:
        wait_for_health(client)
        for name in names:
            path = EXAMPLES / f"{name}.png"
            with path.open("rb") as fh:
                response = client.post(
                    f"{BASE}/api/extract",
                    files={"image": (path.name, fh, "image/png")},
                )
            body = response.json()
            (EXAMPLES / f"{name}.json").write_text(json.dumps(body, indent=2, ensure_ascii=False), encoding="utf-8")
            (EXAMPLES / f"{name}_raw.txt").write_text(body.get("raw_text", ""), encoding="utf-8")
            receipt = body.get("receipt", {})
            print(f"{name}: HTTP {response.status_code} in {body.get('elapsed_ms')} ms")
            print(f"  merchant={receipt.get('merchant')!r} total={receipt.get('total_cents')} items={len(receipt.get('items', []))}")
            print(f"  issues={[i['code'] for i in body.get('issues', [])]}")
            if "error" in body:
                print(f"  error={body['error']}: {body.get('message', '')}")


if __name__ == "__main__":
    main()
