# SnapSplit

**Split the receipt, not the friendship.** Photograph a paper receipt; the local
[VisionPsy2-850M](https://huggingface.co/qvac/VisionPsy2-850M) model reads it into structured JSON,
SnapSplit checks the arithmetic, you correct anything the model misread, assign each item to the
people who had it, and everyone sees exactly what they owe — down to the cent.

Built for the [VisionPsy Hackathon](https://dorahacks.io/hackathon/visionpsy/detail), **Track 1:
Everyday apps**. Everything runs on your machine: the image, the model, and the maths never leave
localhost.

![SnapSplit after correcting a blurry receipt](docs/screenshots/result.png)

## What it does

1. Upload a receipt photo (JPEG, PNG or WebP, up to 10 MB).
2. `llama-mtmd-cli` runs VisionPsy2-850M locally and returns one JSON object:
   merchant, currency, items (name, qty, unit price, line total), subtotal, tax, tip, total.
3. SnapSplit converts everything to integer cents and checks the arithmetic:
   `quantity × unit price = line total`, items add up to subtotal, and subtotal + tax + tip equals
   the printed total. Mismatches appear as visible warnings.
4. You fix the editable fields (the warning clears as soon as the numbers reconcile), choose who
   shared each item, and press **Split the bill**.
5. Each person's total = their items + a proportional share of tax and tip. Totals always add up
   exactly to items + tax + tip; leftover cents go to the earliest listed person.

Results on three receipts (including a blurry one and a confusing one with a crossed-out item and
handwritten service charge) are in [RESULTS.md](RESULTS.md).

## How VisionPsy2 is used

- Model: `qvac/VisionPsy2-850M-GGUF` — `VisionPsy2-850M-q4_k_m-imat.gguf` (442 MB) plus
  `mmproj-VisionPsy2-850M-q8.gguf` (108 MB), Apache 2.0.
- Runtime: llama.cpp **b11938** `llama-mtmd-cli` (CPU build works; a CUDA build can be dropped into
  `models/bin/` instead).
- Prompt (`snapsplit/model.py`): ask for one strict JSON object, amounts as decimals like `12.50`,
  copy only what is printed, `tip` 0 when absent.
- Decoding: greedy (`--temp 0`), `-n 512`, `--jinja`.
- The model card suggests `--chat-template-kwargs '{"enable_thinking": false}'`, but the b11938
  `llama-mtmd-cli` binary rejects that flag. SnapSplit omits it; the bundled template emitted plain
  JSON with no thinking block in every run recorded in `RESULTS.md`.
- Model output is never trusted blindly: the arithmetic validator and the editable correction step
  are the point of the app.

## Architecture

```
static/index.html + app.js + style.css
        │ upload (multipart)                 │ split (JSON)
        ▼                                    ▼
   FastAPI app.py ──► model.extract_text ──► llama-mtmd-cli (local subprocess)
        │                 │
        │                 └─► receipt.parse_receipt ─► validate.validate_receipt
        └─► split.split_bill (integer-cent allocation)
```

| File | Responsibility |
|---|---|
| `snapsplit/receipt.py` | Parse money strings/numbers to integer cents, pull the first JSON object out of model output, normalise into the receipt shape |
| `snapsplit/validate.py` | Arithmetic checks: `EMPTY_RECEIPT`, `ITEM_LINE_MISMATCH`, `ITEMS_SUBTOTAL_MISMATCH`, `TOTAL_MISMATCH`, `SUSPICIOUS_AMOUNT` |
| `snapsplit/split.py` | Validate people/items, split item lines, allocate tax and tip by largest remainder, exact-cent totals |
| `snapsplit/model.py` | Prompt, command builder, readiness check, subprocess runner with timeout |
| `snapsplit/app.py` | FastAPI app and the four HTTP endpoints |
| `snapsplit/static/` | Single-page UI with no build step, no framework, no CDN |
| `scripts/` | Model download, example receipt generator, example runner |
| `examples/` | Three receipt images, raw model text, saved API responses, final splits |
| `tests/` | Unit tests for parsing, validation, splitting, model command; API tests; one real-model smoke test |

## Requirements

- Python 3.10 or newer (tested on 3.14.6; `uv` 0.11.31)
- [uv](https://docs.astral.sh/uv/) (or plain `pip` in a virtualenv)
- About 1 GB of disk for the model files and llama.cpp, and ~2 GB RAM free
- Windows, Linux or macOS. The setup below is shown for PowerShell on Windows; Linux/macOS
  equivalents are one line each.

Tested on: Windows 11, Intel i5-8365U (4 cores / 8 threads, no GPU), 15.8 GB RAM. A receipt takes
roughly 27–34 seconds on that CPU.

## Quickstart

```powershell
git clone https://github.com/AyinkxLab/snapsplit.git
cd snapsplit

# 1. Python environment and dependencies
uv venv
uv pip install -e . pytest httpx

# 2. Download the two GGUF files into models\ (resumable, about 550 MB total)
.venv\Scripts\python.exe scripts\download_model.py

# 3. Get llama.cpp b11938 and unpack the CLI into models\bin\
#    Windows CPU build used for the recorded results:
#    https://github.com/ggml-org/llama.cpp/releases/download/b11938/llama-b11938-bin-win-cpu-x64.zip
#    Extract the zip so that models\bin\llama-mtmd-cli.exe exists next to its DLLs.
#    (Linux/macOS: download the matching b11938 release archive from
#     https://github.com/ggml-org/llama.cpp/releases/tag/b11938, extract it, and copy
#     llama-mtmd-cli plus every shared library beside it from the archive into models/bin/.)

# 4. Run the app
.venv\Scripts\python.exe -m snapsplit
# open http://127.0.0.1:8000
```

Check that the backend is ready:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
# ready : True, missing : {}, hint :
```

`POST /api/extract` refuses with a setup hint (HTTP 503) when a model file or the llama binary is
missing, so a forgotten download fails loudly instead of half-working.

### Where to put files / override paths

Defaults, relative to the repo root:

| Setting | Env var | Default |
|---|---|---|
| llama binary | `SNAPSPLIT_LLAMA` | `models/bin/llama-mtmd-cli.exe` (Windows) or `models/bin/llama-mtmd-cli` |
| main model GGUF | `SNAPSPLIT_MODEL` | `models/VisionPsy2-850M-q4_k_m-imat.gguf` |
| vision projector GGUF | `SNAPSPLIT_MMPROJ` | `models/mmproj-VisionPsy2-850M-q8.gguf` |
| CPU threads | `SNAPSPLIT_THREADS` | all logical CPUs |

`models/` is gitignored; nothing large is committed.

## Tests

```powershell
.venv\Scripts\python.exe -m pytest -q
# 72 passed on the reference machine, including a real-model smoke test
```

- `tests/test_receipt.py` — money parsing (commas, currency symbols, European decimals, float trap),
  JSON extraction from fences/prose, defaults, garbage rejection.
- `tests/test_validate.py` — every validation code fires on its fixture and not on a clean receipt.
- `tests/test_split.py` — equal split, per-item assignment, proportional tax/tip, remainder cents,
  unassigned items, invalid inputs, and the sum invariant.
- `tests/test_model.py` — command flags, health status, subprocess error/timeout paths.
- `tests/test_api.py` — every endpoint and error shape; the real-model test skips when the model
  files or `examples/receipt_clean.png` are absent.

No test needs network access. The real-model smoke test takes ~30 s on CPU.

## API

| Method and path | Body | Success | Errors |
|---|---|---|---|
| `GET /` | — | `200` HTML page | — |
| `GET /api/health` | — | `200 {"ready": true, "missing": [], "hint": ""}` | `503 {"ready": false, "missing": [...], "hint": "..."}` |
| `POST /api/extract` | multipart field `image` (JPEG/PNG/WebP, ≤ 10 MB) | `200 {"receipt": {...}, "issues": [...], "raw_text": "...", "elapsed_ms": 26725}` | `400 {"error": "bad_upload", "message": "..."}`, `422 {"error": "extraction_failed", "message": "...", "raw_text": "..."}`, `502 {"error": "model_error", "message": "..."}`, `503 {"error": "model_unavailable", "message": "..."}` |
| `POST /api/split` | `{"people": ["You","Friend"], "items": [{"name": "Rice", "line_total_cents": 500}], "assignments": [[0]], "tax_cents": 120, "tip_cents": 160}` | `200 {"people": [...], "grand_total_cents": 780, "unassigned_warnings": []}` | `422 {"error": "invalid_request", "message": "..."}` |

Notes:

- All money in requests and responses is **integer cents**; the UI converts the decimal strings
  you type into cents.
- `assignments[i]` is a list of person indices for item `i`. `null` or a missing index means
  "everyone"; an explicit empty list `[]` also means everyone but is reported in
  `unassigned_warnings`.
- Tax and tip are allocated in proportion to each person's item subtotal using largest-remainder
  rounding, so the sum of person totals equals `items + tax + tip` exactly.
- `examples/receipt_*.json` show real `/api/extract` responses.

The receipt JSON shape:

```json
{
  "merchant": "CORNER SHOP",
  "currency": "USD",
  "items": [
    {"name": "Milk", "qty": 1, "unit_price_cents": 300, "line_total_cents": 300},
    {"name": "Bread", "qty": 2, "unit_price_cents": 200, "line_total_cents": 400}
  ],
  "subtotal_cents": 1150,
  "tax_cents": 92,
  "tip_cents": 0,
  "total_cents": 1242
}
```

## Reproducing the Track 1 examples

```powershell
# with the server running in another terminal
.venv\Scripts\python.exe scripts\run_examples.py
```

This posts the three images in `examples/` through `/api/extract` and rewrites
`examples/receipt_*.json` and `examples/receipt_*_raw.txt`. `scripts/make_examples.py` regenerates
the synthetic receipt images. Expected vs model answers, the corrections made in the UI, and the
final per-person splits are documented in [RESULTS.md](RESULTS.md).

## Privacy and limitations

- **Local only.** The page loads no CDN scripts or fonts, sends no telemetry, and makes no cloud
  calls. The receipt is sent to the FastAPI server on `127.0.0.1`, written to a temporary directory
  for the duration of the llama.cpp call, and deleted when that request finishes. `models/` and the
  venv are ignored by git.
- **The model can misread receipts.** In the recorded runs it missed a printed tip once and read a
  crossed-out item and a handwritten service charge wrong. The arithmetic warnings caught all three
  mistakes, but they cannot catch a misread that happens to keep the sums valid. The UI exists so a
  human can check the fields against the paper before splitting.
- **Currency is a label, not a conversion.** The app displays the symbol/code returned by the model
  and sums the numbers as printed. The model usually returns a code such as `USD` even when the
  receipt uses `$`.
- Single currency per receipt, no persistence/accounts/payments, no OCR fallback, no fine-tuning.
  Not financial software; the service-charge/tax/tip classification is whatever the model read plus
  your corrections.
- Processing is serial in the current UI: one receipt at a time, roughly 27–34 s per receipt on the
  reference CPU.

## Hackathon Track 1 mapping

| Requirement | Where |
|---|---|
| Three examples, including one blurry/incomplete/confusing | `examples/receipt_clean.png`, `receipt_blurry.png`, `receipt_confusing.png`; documented in `RESULTS.md` |
| For each: image, expected answer, model answer, final result, corrections | `RESULTS.md` tables + `examples/receipt_*_raw.txt` and `examples/receipt_*.json` |
| Model setup and reproducibility | README Quickstart, `scripts/download_model.py`, pinned llama.cpp b11938, `pyproject.toml` |
| One tricky case and what was learned | "Example 3 — confusing receipt" in `RESULTS.md` |
| Public repository | `https://github.com/AyinkxLab/snapsplit` |

## Licences and credits

- VisionPsy2-850M: Apache 2.0, © QVAC / Tether AI Research — https://huggingface.co/qvac/VisionPsy2-850M
- GGUF quantisations: https://huggingface.co/qvac/VisionPsy2-850M-GGUF
- llama.cpp: MIT — https://github.com/ggml-org/llama.cpp
- Reference repository from the model card: https://github.com/tether-ai-research/qvac-visionpsy2
