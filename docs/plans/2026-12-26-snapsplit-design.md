# SnapSplit design

Date: 2026-12-26. Status: approved by the user on 2026-12-27.

## Intent

SnapSplit is a VisionPsy Hackathon (Track 1: Everyday apps) entry. A user photographs a paper receipt; the local VisionPsy2-850M model extracts merchant, line items, tax, tip and total as structured JSON; the app checks the numbers with arithmetic and lets a group split the bill item by item. It serves friends splitting a restaurant or grocery bill and demonstrates VisionPsy2 on document/OCR input without sending receipts to a third party.

Success: a stranger can clone the repo, follow RESULTS.md, run the app on their own machine, and reproduce the three documented receipt examples (including one blurry/incomplete/confusing receipt) with corrections and final output shown.

## Goals, non-goals, anti-goals

Goals:
- End-to-end local flow: upload receipt image → extracted JSON → arithmetic validation → editable items → split among people → per-person totals.
- Every listed number is integer cents; totals always add up exactly to the items + tax + tip.
- Reproducible results: README with setup, RESULTS.md with exact prompts, images, raw model output, expected vs final output.

Non-goals: accounts, cloud hosting, database, payment, multiple currencies, mobile app, recipe-style line-item splitting, menu lookup.

Anti-goals: silently trusting model output (arithmetic check and visible corrections are the point); a demo that hides the hard receipt; heavy infrastructure that a judge cannot run.

## Constraints

- Model: qvac/VisionPsy2-850M, Apache 2.0, ~850M params (HF model card). Thinking disabled and greedy decoding recommended (model card).
- Hardware here: CPU-only Intel i5-8365U, 4 cores / 8 threads, 15.8 GB RAM, no NVIDIA GPU; Windows PowerShell 5.1, Python 3.13.14, uv 0.11.31, git 2.54.0, Node 24.18.0. **Env:** Windows, PowerShell 5.1 shell tool; project at `C:\Users\USER\projects\snapsplit`.
- Runtime: llama.cpp upstream build b11938 with `llama-mtmd-cli --chat-template-kwargs '{"enable_thinking":false}'` (model card); GGUF q4_k_m 442 MB + mmproj q8 108 MB (HF qvac/VisionPsy2-850M-GGUF). Exact Windows asset and CLI flags to be verified at build time.
- Hackathon: submissions Jan 11–17 2027; repo public; ≤2 min public video; RESULTS.md required; Track 1 needs 3 examples incl. one blurry/incomplete/confusing.

## Approach

Option A (chosen): Python FastAPI server + one static HTML/CSS/JS page (no build step, no CDN) + pure Python `receipt.py` / `split.py` modules tested with pytest. Model runs locally through llama.cpp GGUF.

Rejected: B) Streamlit/Gradio-only UI — faster to write but weaker control over correction workflow and harder to show exact per-item assignment. C) Transformers CPU backend only — simpler install but slower on this hardware; can be added later behind the same interface if llama.cpp fails. D) Notebook/CLI only — weak demo for "everyday app".

## Design

```
static/index.html + app.js + style.css
        │ upload (multipart)          │ split (JSON)
        ▼                             ▼
   FastAPI app.py  ──► extract.py ──► llama.cpp (llama-mtmd-cli)
        │                 │
        │                 └─► parse JSON ─► validate.py (issues)
        └─► split.py (integer-cent allocation)
```

- `extract.py`: builds the prompt, runs the backend, extracts the first JSON object from the response, normalizes money to integer cents. Failure → HTTP 422 with the raw model text so the user can see what happened.
- `validate.py`: pure function `validate_receipt(receipt) -> list[Issue]` with codes and severities (see Specification).
- `split.py`: pure function `split_bill(people, items, assignments, tax_cents, tip_cents) -> SplitResult`. Item lines are divided among their assignees (remainder cents go to the earliest listed assignee); tax and tip are allocated proportionally to each person's item subtotal using largest-remainder rounding so the sum of shares equals subtotal + tax + tip exactly.
- `app.py`: `GET /` serves the page; `GET /api/health` reports backend/model readiness; `POST /api/extract` (image upload, size/type limited) returns receipt + issues + raw model text + elapsed ms; `POST /api/split` returns per-person lines and totals.
- `index.html`: upload zone → processing state with elapsed time → editable receipt table (name, qty, unit price, line total), tax/tip/total fields, validation banner with each issue → people names → per-item assignee checkboxes (default Everyone) → per-person totals. Corrections the user makes are shown in a "corrections" note area for the write-up.
- Errors: model not installed → health shows setup hint; unreadable JSON → 422 with raw output; non-image/too-large upload → 400; bad split input → 422 with field error. No silent fallbacks.

Testing: pytest unit tests for parse/normalise, every validation code, split allocation invariants (shares sum to total, remainder handling, one person, unassigned items, empty inputs); optional slow integration test invoking the real backend guarded by env var. Manual browser check of the full flow. RESULTS.md produced from real runs on three receipts.

## Specification

### Inputs

| Input | Type | Required | Constraints | Default |
|---|---|---|---|---|
| Receipt image | JPEG/PNG/WebP upload, ≤ 10 MB | yes | multipart field `image` | none |
| Item name | string | yes | 1–120 chars, trimmed | from model |
| Quantity | number | no | > 0, ≤ 999 | 1 |
| Unit price / line total | decimal money, ≤ 2 dp | yes | ≥ 0, ≤ 100000; converted to integer cents | from model |
| Tax, tip | decimal money, ≤ 2 dp | no | ≥ 0 | from model, else 0 |
| People | list of names | yes for split | 1–20 non-empty unique names (case-insensitive), ≤ 40 chars | none |
| Assignments | map item index → person indices | no | every index non-empty; missing index = shared by everyone | everyone |

### Outputs

| Case | Result | Shape |
|---|---|---|
| Extract success | 200 | `{receipt:{merchant,currency,items:[{name,qty,unit_price_cents,line_total_cents}],subtotal_cents,tax_cents,tip_cents,total_cents}, issues:[{code,severity,message,item_index?}], raw_text, elapsed_ms}` |
| Extraction failure (no parseable JSON) | 422 | `{error:"extraction_failed", raw_text}` |
| Bad upload | 400 | `{error:"bad_upload", message}` |
| Split success | 200 | `{people:[{name, items:[{name, amount_cents}], items_subtotal_cents, tax_share_cents, tip_share_cents, total_cents}], grand_total_cents, unassigned_warnings:[]}` |
| Split invalid input | 422 | `{error, message}` |

Validation codes: `EMPTY_RECEIPT` (no items or total ≤ 0, error), `ITEM_LINE_MISMATCH` (|qty×unit − line_total| > 1 cent, warning), `ITEMS_SUBTOTAL_MISMATCH` (|Σ line_total − subtotal| > 2 cents when subtotal present, warning), `TOTAL_MISMATCH` (|subtotal + tax + tip − total| > 2 cents when subtotal present, else |Σ line_total + tax + tip − total| > 2 cents, warning), `SUSPICIOUS_AMOUNT` (any amount < 0 or > 10000000 cents, warning). If `subtotal_cents` is null/0, expected items total is `total − tax − tip`.

### Edge cases

| Case | Input | Expected behaviour |
|---|---|---|
| Empty model output / prose with no JSON | extraction | 422 `extraction_failed`, raw text returned; UI shows it |
| JSON wrapped in code fences or extra prose | extraction | first balanced `{...}` parsed; still works |
| Missing optional fields | items without tip, qty, currency | defaults: tip 0, qty 1, currency from model or "$" |
| Money as "$1,234.50" or numbers | amounts | normalised to integer cents using decimal parsing, never floats |
| Blurry/crumpled receipt with misread total | validation | mismatch issue shown; user corrects, split uses corrected values |
| One person | split | that person owes subtotal + tax + tip |
| Item shared by 2+ people, not divisible | split | earlier assignee gets remainder cents; sum exact |
| Item assigned to nobody via missing index | split | shared by everyone |
| Empty people list / duplicate names | split | 422 with message |
| Model file missing / llama binary missing | health/extract | 503 with setup hint, no crash |
| Tax/tip nonzero with no items | split | 422 (nothing to split) |

### Acceptance criteria

- [ ] `parse_receipt_json` returns normalised integer-cent receipt from valid JSON, from fenced JSON, and raises a typed error otherwise (unit tests).
- [ ] Each validation code fires on its fixture and does not fire on a clean receipt (unit tests).
- [ ] For every split test case, `sum(person.total_cents) == items subtotal + tax + tip` and no share is negative (unit tests).
- [ ] Equal share of a 3-person item of 10.00 yields 3.34 / 3.33 / 3.33.
- [ ] `POST /api/extract` with a real receipt returns 200 and issues list within 120 s on this machine; with garbage image returns 200 or 422, never 500 (manual/integration).
- [ ] Browser flow works end to end: upload, edit an item, assign items, see per-person totals (manual).
- [ ] `GET /api/health` returns 200 only when both model file and llama binary are present, else 503 with hint.
- [ ] Three real receipt examples (incl. one blurry/incomplete/confusing) recorded in RESULTS.md with model answer, corrections, final output.
- [ ] A fresh clone can install and run following only README.md.
- [ ] README states where the model runs locally and that no receipt leaves the machine.

### Out of scope

- Cloud/remote inference, auth, persistence, payment, currency conversion, multi-language UI, OCR fallback, fine-tuning, computer-use track.

## Decisions

User:
- Chose SnapSplit (Track 1) over computer-use / game LoRA.

Agent's calls (provisional until approved):
- Stack: FastAPI + vanilla HTML/JS, no build step, no CDN.
- Runtime: llama.cpp GGUF q4_k_m + mmproj q8 (`llama-mtmd-cli`), because this laptop has no GPU; Transformers CPU as fallback behind the same `run_model` function if llama.cpp setup fails.
- All money in integer cents; single currency per receipt, symbol from model.
- Split supports per-item assignment with default "Everyone" and proportional tax/tip allocation.
- No database; all state lives in the browser page.

## Sources

- VisionPsy hackathon page: https://dorahacks.io/hackathon/visionpsy/detail (fetched 2026-12-26).
- VisionPsy2-850M model card: https://huggingface.co/qvac/VisionPsy2-850M (fetched 2026-12-26).
- GGUF repo: https://huggingface.co/qvac/VisionPsy2-850M-GGUF (fetched 2026-12-26).
- Reference repo: https://github.com/tether-ai-research/qvac-visionpsy2 (fetched 2026-12-26).
