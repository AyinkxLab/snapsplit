# SnapSplit Implementation Plan

> For the executing agent: use godmode:inline-execution to run this plan task by task.
> Steps use checkboxes for tracking.

**Goal:** Ship SnapSplit — a local web app that reads a receipt photo with VisionPsy2-850M, checks the arithmetic, lets friends assign items, and shows exact per-person totals.
**Design:** docs/plans/2026-12-26-snapsplit-design.md
**Architecture:** FastAPI serves a static page and two JSON endpoints. A llama.cpp subprocess runs the GGUF model; pure-Python modules parse the receipt, validate its arithmetic, and split the money in integer cents.
**Stack:** Python 3.13, FastAPI, uvicorn, python-multipart, Pillow, pytest, httpx; llama.cpp b11938 (`llama-mtmd-cli`); VisionPsy2-850M GGUF q4_k_m + mmproj q8; vanilla HTML/CSS/JS, no build step.

## Global Constraints
- All money is integer cents end to end; parse decimal strings with `Decimal`, never binary float.
- Local only: no CDN, no telemetry, no cloud calls at runtime; `models/` is gitignored.
- Model invocation: image first then text, thinking disabled (`--chat-template-kwargs '{"enable_thinking": false}'`), temperature 0.
- API error shapes: `{"error": "<code>", "message": "..."}` (extract 422 also returns `raw_text`).
- Python 3.10+ compatible; runs on Windows PowerShell 5.1 and on Linux/macOS.
- Every test runs without the model; model-dependent tests skip when GGUF files are absent.

## Review Focus
1. Model output that is valid JSON but wrong shape (list, nested object, item missing price) → must not crash; yields `EMPTY_RECEIPT` or defaults, never a 500.
2. Receipt with commas/decimal commas or currency symbols (`$1,234.50`, `12,50`, `₦2,000`) → parsed to cents, not `NaN`/crash.
3. Model wraps JSON in prose or code fences, or prints a second `{` in an item name → first balanced object wins.
4. Split with a zero-price item, tax only, or a person assigned nothing → totals still sum exactly to items + tax + tip.
5. Oversized or non-image upload, missing file field → 400/413/422 JSON, not 500.

## Sources
- Design doc `docs/plans/2026-12-26-snapsplit-design.md` (2026-12-27).
- HF model card https://huggingface.co/qvac/VisionPsy2-850M (checked 2026-12-26): `transformers>=5.9`, GGUF, `enable_thinking=False`, greedy.
- llama.cpp b11938 Windows CPU release asset and `llama-mtmd-cli --help` (checked 2026-12-27): `-m`, `--mmproj`, `--image`, `-p`, `--jinja`, `--chat-template-kwargs`, `--temp`, `-n`, `-t`.

## File Map
| File | Action | Responsibility |
|---|---|---|
| `.gitignore` | Create | Ignore `models/`, `.venv/`, caches, `.env` |
| `pyproject.toml` | Create | Project metadata, dependencies, pytest config |
| `snapsplit/__init__.py` | Create | Package marker |
| `snapsplit/receipt.py` | Create | `parse_money_cents`, `parse_receipt(raw_text) -> dict`, `normalize_receipt(data) -> dict` |
| `snapsplit/validate.py` | Create | `validate_receipt(receipt) -> list[dict]` |
| `snapsplit/split.py` | Create | `split_bill(people, items, assignments, tax_cents, tip_cents) -> dict`, `SplitError` |
| `snapsplit/model.py` | Create | `model_status()`, `extract_text(image_path) -> str`, `PROMPT` |
| `snapsplit/app.py` | Create | FastAPI app: `GET /`, `/api/health`, `/api/extract`, `/api/split`; `run_extraction(path) -> str` |
| `snapsplit/static/index.html`, `app.js`, `style.css` | Create | Receipt upload, editable result, assignment, totals |
| `snapsplit/__main__.py` | Create | `python -m snapsplit` → uvicorn on 127.0.0.1:8000 |
| `scripts/download_model.py` | Create | Download GGUF files into `models/` with resume and size check |
| `scripts/make_examples.py` | Create | Render 3 synthetic receipt PNGs into `examples/` |
| `tests/test_receipt.py`, `test_validate.py`, `test_split.py`, `test_api.py` | Create | Unit + API tests |
| `README.md` | Create | Setup, model download, run, test, architecture, limitations |
| `RESULTS.md` | Create | Track 1 results: 3 receipts, model answer, corrections, final split, timing |
| `examples/*.png`, `examples/*.json` | Create | Test receipts and saved raw model outputs |

---

### Task 1: Repo skeleton and dependencies

**Files:** Create `.gitignore`, `pyproject.toml`, `snapsplit/__init__.py`, `snapsplit/__main__.py`; commit existing design doc.
**Covers:** fresh-clone reproducibility.
**Interfaces:** Produces `python -m snapsplit` entry point; `uv run pytest`.

- [ ] **Step 1:** Write `.gitignore` (`models/`, `.venv/`, `__pycache__/`, `.pytest_cache/`, `*.pyc`, `.env`, `tmp/`).
- [ ] **Step 2:** Write `pyproject.toml`: name `snapsplit`, version `0.1.0`, `requires-python = ">=3.10"`, deps `fastapi`, `uvicorn`, `python-multipart`, `pillow`; dev group `pytest`, `httpx`; pytest `testpaths = ["tests"]`.
- [ ] **Step 3:** `uv venv; uv pip install -e . pytest httpx` → `uv run python -c "import fastapi, PIL; print('ok')"` prints `ok`.
- [ ] **Step 4:** `snapsplit/__main__.py` runs `uvicorn.run("snapsplit.app:app", host="127.0.0.1", port=8000)`.
- [ ] **Step 5:** Commit: `chore: scaffold project and commit design`.

### Task 2: Receipt parsing (money + model JSON)

**Files:** Create `snapsplit/receipt.py`, `tests/test_receipt.py`.
**Covers:** Inputs/Outputs for extraction, parse failure 422 source, Review Focus 1–3.
**Interfaces:** Produces `parse_money_cents(value) -> int | None`, `extract_json_object(raw: str) -> dict`, `normalize_receipt(data: dict) -> dict`, `parse_receipt(raw: str) -> dict`.

- [ ] **Step 1: Failing tests** in `tests/test_receipt.py`:

```python
from snapsplit.receipt import parse_money_cents, extract_json_object, parse_receipt

def test_money_strings():
    assert parse_money_cents("$1,234.50") == 123450
    assert parse_money_cents("12.5") == 1250
    assert parse_money_cents(12.5) == 1250
    assert parse_money_cents("0.29") == 29          # float trap
    assert parse_money_cents("₦2,000") == 200000
    assert parse_money_cents("-3.00") == -300
    assert parse_money_cents(None) is None
    assert parse_money_cents("free") is None

def test_extract_json_from_fence_and_prose():
    raw = 'Sure! Here is the receipt:\n```json\n{"merchant": "A", "items": []}\n```\nDone.'
    assert extract_json_object(raw)["merchant"] == "A"
    assert extract_json_object('{"merchant": "A", "note": "x { y", "total": 1}')["total"] == 1
    assert extract_json_object("no json here") is None   # raises LookupError? see impl
```

Also: `test_parse_receipt_defaults` (missing tip → 0, missing qty → 1, missing currency → "$", missing line_total computed from qty × unit_price as `round(qty * unit_price_cents)`), `test_parse_receipt_garbage_raises` (`ValueError` on no object or non-dict), `test_item_without_price_is_kept` (line_total_cents 0).

- [ ] **Step 2:** Run `uv run pytest tests/test_receipt.py -q` → FAIL `ModuleNotFoundError: snapsplit.receipt` (or ImportError).
- [ ] **Step 3:** Implement in `snapsplit/receipt.py`:
  - `parse_money_cents(value) -> int | None`: bool→None; int→value*100; Decimal/float/str→ strip spaces, currency symbols (`$€£¥₦#`), thousands commas; if both `.` and `,` present treat rightmost as decimal separator (European `1.234,50` support: `1.234,50`→123450); parentheses or leading `-` → negative; `Decimal` quantize half-up to 2 dp × 100 → int; invalid → None.
  - `extract_json_object(raw) -> dict | None`: scan for balanced `{...}` respecting JSON string escapes, `json.loads` each candidate from earliest `{`, return first dict.
  - `normalize_receipt(data) -> dict`: schema from design; `merchant` str default `"Unknown"`; `currency` str default `"$"`; items: keep dict entries, `name` default `"Item N"`, `qty` default 1 (Decimal-parse, fallback 1), `unit_price_cents`/`line_total_cents` from money parse, fill missing side (`line_total = round(qty*unit)`), missing both → 0; `subtotal_cents`/`tax_cents`/`tip_cents`/`total_cents`: money or None, with `tip_cents` default 0, `subtotal_cents` default None, `total_cents` default None. qty JSON-serializable (int if integral else float).
  - `parse_receipt(raw) -> dict`: extract object → ValueError("model output contained no JSON object") if None; normalize.
- [ ] **Step 4:** `uv run pytest tests/test_receipt.py -q` → all pass.
- [ ] **Step 5:** Commit `feat: parse receipt JSON from model output`.

### Task 3: Arithmetic validation

**Files:** Create `snapsplit/validate.py`, `tests/test_validate.py`.
**Covers:** validation codes in design.
**Interfaces:** Consumes receipt dict from Task 2. Produces `validate_receipt(receipt: dict) -> list[dict]` where each issue is `{"code","severity","message"[, "item_index"]}`.

- [ ] **Step 1: Failing tests** in `tests/test_validate.py` using a helper `receipt(**over)` built from a clean receipt: items `[{"name":"Milk","qty":1,"unit_price_cents":300,"line_total_cents":300},{"name":"Bread","qty":2,"unit_price_cents":200,"line_total_cents":400}]`, subtotal 700, tax 70, tip 0, total 770 → `validate_receipt` is `[]`. Tests: `test_clean`, `test_empty_receipt` (items=[] → EMPTY_RECEIPT error; total=0 → EMPTY_RECEIPT), `test_item_line_mismatch` (qty 2, unit 200, line 300 → ITEM_LINE_MISMATCH warning with item_index 3? use index 1), `test_subtotal_mismatch` (subtotal 600 → ITEMS_SUBTOTAL_MISMATCH), `test_total_mismatch_with_subtotal` (total 800 → TOTAL_MISMATCH), `test_total_mismatch_without_subtotal` (subtotal None, total 900 → TOTAL_MISMATCH because 700+70 != 900), `test_missing_total_no_total_mismatch` (total None → no TOTAL_MISMATCH), `test_suspicious_amount` (line_total_cents -100 → SUSPICIOUS_AMOUNT and TOTAL mismatch maybe; assert any issue code SUSPICIOUS_AMOUNT; 10_000_001 → SUSPICIOUS_AMOUNT).
- [ ] **Step 2:** Run `uv run pytest tests/test_validate.py -q` → FAIL import error.
- [ ] **Step 3:** Implement `validate_receipt`: tolerance 1 cent for item line, 2 cents for subtotal/total; SUSPICIOUS for any item unit/line < 0 or > 10_000_000; EMPTY_RECEIPT error if no items or total is None/<=0 (report separately). If subtotal is not None and >0: compare Σ line_total vs subtotal; total check expected = subtotal + tax + tip. Else (subtotal None or 0): total check expected = Σ line_total + tax + tip only when total is not None. Severity: warnings except EMPTY_RECEIPT.
- [ ] **Step 4:** `uv run pytest tests/test_validate.py -q` → pass.
- [ ] **Step 5:** Commit `feat: validate receipt arithmetic`.

### Task 4: Bill splitting

**Files:** Create `snapsplit/split.py`, `tests/test_split.py`.
**Covers:** split endpoint behaviour in design, Review Focus 4.
**Interfaces:** Produces `SplitError(ValueError)` and `split_bill(people: list[str], items: list[dict], assignments: list[list[int]] | None, tax_cents: int, tip_cents: int) -> dict`.

- [ ] **Step 1: Failing tests** in `tests/test_split.py`: `test_equal_three_way` (one item `Coffee` line_total_cents 1000, people A/B/C, tax 0 tip 0 → totals `[334, 333, 333]`, grand_total 1000); `test_item_shares` (items 1200 shared A,B and 500 assigned C only → A 600, B 600, C 500; grand 2300); `test_proportional_tax` (items A 300, B 700, tax 100 → A items 300 tax 30, B tax 70; tip 0; totals 330/770); `test_tax_rounding_exact` (A 1, B 1, C 1, tax 100 → each tax 34,33,33 in order; grand 103); `test_unassigned_item_shared_and_warned` (assignments `[[]]` → unassigned_warnings length 1, split among all); `test_missing_assignments_shared` (assignments None → shared); `test_zero_items_total_but_tax` (items 0 + tax 100 across 2 → 50/50); `test_rejects` parametrised: no people, 21 people, duplicate names case-insensitive, blank name, 41-char name, no items, negative tax, invalid item index, negative item amount, item name empty, >120 chars, qty not required in split path; each raises `SplitError` with message. `test_sum_invariant` loops over several random-ish fixed cases asserting `sum(totals) == sum(line_totals) + tax + tip` and `grand_total_cents` equal.
- [ ] **Step 2:** Run `uv run pytest tests/test_split.py -q` → FAIL import error.
- [ ] **Step 3:** Implement: validation per design (people 1–20, stripped unique case-insensitive, ≤40; items non-empty, name 1–120, line_total_cents int 0..100000; tax/tip ints 0..100000; assignments per item list of valid unique person indices; empty/missing → everyone + warning). Integer division remainder to earliest listed assignee. Tax and tip each allocated by largest remainder on weights `person items_subtotal_cents` (if total weight 0, equal weights). Build result shape from design: `people[{name, items[{name,amount_cents}], items_subtotal_cents, tax_share_cents, tip_share_cents, total_cents}]`, `grand_total_cents`, `unassigned_warnings`.
- [ ] **Step 4:** `uv run pytest tests/test_split.py -q` → pass.
- [ ] **Step 5:** Commit `feat: split bills with exact cent allocation`.

### Task 5: Model runner + download script

**Files:** Create `snapsplit/model.py`, `scripts/download_model.py`, `tests/test_model.py`.
**Covers:** model setup 40% + reproducibility 20%; health readiness.
**Interfaces:** Produces `model_status() -> dict` (`{"ready": bool, "missing": [str], "hint": str}`), `extract_text(image_path: str) -> str`, `PROMPT: str`, `build_command(image_path: str) -> list[str]`.

- [ ] **Step 1: Failing tests** `tests/test_model.py`: `test_command_flags` (patch env `SNAPSPLIT_LLAMA`, `SNAPSPLIT_MODEL`, `SNAPSPLIT_MMPROJ`; assert command contains `-m`, `--mmproj`, `--image`, `-p PROMPT`, `--temp 0`, `--jinja`, `--chat-template-kwargs` with `enable_thinking` false); `test_status_missing` (env points to nonexistent paths → ready False, missing non-empty, hint mentions download_model); `test_prompt_mentions_schema_fields` (merchant, items, total).
- [ ] **Step 2:** Run → FAIL import error.
- [ ] **Step 3:** Implement `model.py`: settings read from env at call time with defaults `models/VisionPsy2-850M-q4_k_m-imat.gguf`, `models/mmproj-VisionPsy2-850M-q8.gguf`, `models/bin/llama-mtmd-cli.exe` on Windows else `models/bin/llama-mtmd-cli` (fallback `shutil.which("llama-mtmd-cli")`). `PROMPT` asks for strict JSON schema, cents-free decimal amounts (e.g. 12.50), currency symbol, `tip` 0 when absent, no prose. `extract_text` runs subprocess with `encoding="utf-8", errors="replace"`, timeout 300s, returns stdout (strip llama log lines that start with `load_`, `llama_`, `print_info`, `build:`, `main:`, `system_info`, `sampler`, or anything before the first `{`? — do NOT filter; parser handles prose), raises `ModelError` on nonzero exit/timeout. `download_model.py` uses `urllib` with Range resume for the two GGUF files, verifies minimum size, prints progress every 10 MB.
- [ ] **Step 4:** `uv run pytest tests/test_model.py -q` → pass.
- [ ] **Step 5:** Verify with real files once download completes: `uv run python -c "from snapsplit.model import model_status; print(model_status())"` → ready True. Run real prompt on a sample image and confirm JSON.
- [ ] **Step 6:** Commit `feat: llama.cpp model runner and model download script`.

### Task 6: FastAPI endpoints

**Files:** Create `snapsplit/app.py`, `tests/test_api.py`.
**Covers:** all endpoint contracts and error cases (Review Focus 5).
**Interfaces:** Consumes Tasks 2–5. Produces FastAPI `app`; module-level `run_extraction(image_path: str) -> str` (tests monkeypatch it); `GET /api/health`, `POST /api/extract`, `POST /api/split`, static `/`.

- [ ] **Step 1: Failing tests** `tests/test_api.py` using `fastapi.testclient.TestClient`:
  - `test_index_served` → 200, contains `SnapSplit`.
  - `test_health_not_ready` with monkeypatched `model_status` → 503 body has `ready: false` and `missing`.
  - `test_health_ready` → 200 `{"ready": true, ...}`.
  - `test_extract_ok` monkeypatch `app.run_extraction` to return fenced JSON for clean receipt → 200, `receipt.merchant == "Corner Shop"`, `issues == []`, `raw_text` echoed, `elapsed_ms` int ≥ 0; monkeypatch `app.model_status` ready.
  - `test_extract_parse_failure` → 422 `{"error": "extraction_failed", "raw_text": ...}`.
  - `test_extract_bad_upload` (field `image` missing; wrong content type; empty bytes; >10MB synthetic bytes? skip huge — test wrong type + missing + empty) → 400 `{"error":"bad_upload"}`.
  - `test_extract_backend_missing` → 503 `{"error":"model_unavailable"}`.
  - `test_split_ok` → 200 totals as Task 4; `test_split_bad_json` / invalid amount → 422 `{"error":"invalid_request", "message": ...}`.
  - `test_extract_with_real_model` skipped unless `model_status()["ready"]`; posts `examples/receipt_clean.png`, asserts 200 and `receipt.total_cents` not None.
- [ ] **Step 2:** Run → FAIL import error.
- [ ] **Step 3:** Implement `app.py`: `create_app()`; static dir from `Path(__file__).parent/"static"`; `/` returns `FileResponse(index.html)`; extract: check `model_status` ready first (503), then upload validation (`content_type` in allowed set and extension derived from type; missing/empty → 400; >10MB → 400 with "larger than 10 MB"), save to `tempfile.TemporaryDirectory`, call `run_extraction`, `parse_receipt`, `validate_receipt`; catch ValueError → 422 extraction_failed; `ModelError` → 502 `{"error":"model_error","message":...}`; `/api/split`: parse JSON body, catch exceptions → 422 invalid_request, call `split_bill`, return result; handle `SplitError` → 422 `{"error":"invalid_request","message":...}`.
- [ ] **Step 4:** `uv run pytest tests/test_api.py -q` → pass (real-model test runs if files present).
- [ ] **Step 5:** Commit `feat: FastAPI endpoints for extraction, splitting, health`.

### Task 7: Browser UI

**Files:** Create `snapsplit/static/index.html`, `app.js`, `style.css`.
**Covers:** browser flow acceptance criterion; UX polish 20%.
**Interfaces:** Consumes `/api/health`, `/api/extract`, `/api/split`.

- [ ] **Step 1:** Build page: header "SnapSplit — split the receipt, not the friendship"; upload dropzone with image preview; "Read receipt" button; status line (model loading notice if health 503); result card: merchant, currency, items table (name, qty, unit, line total inputs), subtotal/tax/tip/total inputs, validation badges; people input (comma-separated, default "You, Friend"); per-item assignment `<select>` (Everyone / person) rebuilt when people change; "Split" button calls `/api/split`; totals table per person with items subtotal, tax share, tip share, total; warning banner for unassigned items. All user text inserted with `textContent` (no innerHTML on API/model data). Money inputs accept decimal strings and send integer cents via `Math.round(parseFloat*100)` with comma stripping; keep one shared `toCents` helper.
- [ ] **Step 2:** Serve `uv run python -m snapsplit` and open http://127.0.0.1:8000; verify layout in browser via chrome-devtools tools (screenshot desktop + narrow viewport), check no console errors.
- [ ] **Step 3:** Commit `feat: single-page receipt splitter UI`.

### Task 8: Examples, README, RESULTS

**Files:** Create `scripts/make_examples.py`, `examples/receipt_clean.png`, `examples/receipt_blurry.png`, `examples/receipt_confusing.png`, `RESULTS.md`, `README.md`.
**Covers:** Track 1 deliverable (3 examples incl. blurry/incomplete/confusing with model answer, expected, corrections, final), reproducibility.

- [ ] **Step 1:** `scripts/make_examples.py` renders synthetic thermal receipts with Pillow + Windows fonts (`C:/Windows/Fonts/cour.ttf`, fallback DejaVu): clean (`Corner Shop`, Milk 1×3.00, Bread 2×2.00, Eggs 1×4.50, subtotal 11.50, tax 0.92, total 12.42), blurry (Gaussian blur + low contrast + slight rotation; merchant "Mama's Kitchen", items with clear total), confusing (cropped/angled + a handwritten "service 10%" line and a scribbled-out item so items don't obviously sum to total; tax/tip present). Commit PNGs; script is reproducible.
- [ ] **Step 2:** Run each through real `/api/extract`, save raw model text and response JSON to `examples/*.json`, record seconds; hand-check expected values and fill RESULTS.md tables: image | expected | model answer | corrections made | final split; include one hard example discussion and timing.
- [ ] **Step 3:** README: what it does, screenshot placeholder-free description, architecture diagram (text), requirements, setup (`uv venv`, `uv pip install -e . --group dev` or `uv pip install -e . pytest httpx`), download model + llama.cpp b11938 per-OS, run, test, API reference, limitations (model can misread, arithmetic check catches many but not all errors; not financial software), privacy (local, images deleted after request), Track 1 mapping.
- [ ] **Step 4:** Commit `docs: examples, results, and README`.

### Task 9: Push to GitHub and final check

**Files:** none.
**Covers:** public repo requirement, user's instruction to push under `AyinkxLab`.

- [ ] **Step 1:** Full suite `uv run pytest -q` → all pass.
- [ ] **Step 2:** `git status` clean except ignored models; confirm no GGUF/zip/venv tracked (`git ls-files`).
- [ ] **Step 3:** Create repo with `GH_TOKEN` from `gh auth token -u Ayinkx`: `gh repo create AyinkxLab/snapsplit --public --source . --remote origin --push`. Expected: repo URL printed; `git ls-remote origin` shows `main`.
- [ ] **Step 4:** Report what remains for the user (demo video, DoraHacks form, real own receipts if preferred).
