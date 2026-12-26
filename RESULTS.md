# SnapSplit — Track 1 results

Three receipt examples, one of them deliberately hard, run end to end through SnapSplit on
2026-12-27. The inputs are synthetic receipts rendered by `scripts/make_examples.py` (Pillow,
courtesy of the Windows `cour.ttf` font); no real personal receipts are published. The raw
model text and the HTTP responses are saved next to each image in `examples/`.

## Setup used for these runs

| Item | Value |
|---|---|
| Machine | Windows 11, Intel i5-8365U (4 cores / 8 threads), 15.8 GB RAM, Intel UHD 620, no NVIDIA GPU |
| Python | 3.14.6 in `.venv` (uv 0.11.31); project requires >= 3.10 |
| Model | `qvac/VisionPsy2-850M-GGUF`: `VisionPsy2-850M-q4_k_m-imat.gguf` (463,741,120 bytes) + `mmproj-VisionPsy2-850M-q8.gguf` (113,564,288 bytes) |
| Runtime | llama.cpp b11938, `llama-mtmd-cli.exe` (win-cpu-x64 release), CPU only |
| Decoding | greedy (`--temp 0`), `-n 512`, `--jinja`, image token first, default model chat template |

The exact prompt is `PROMPT` in `snapsplit/model.py`:

> Read this receipt image and return only one JSON object, no prose. Use this exact shape:
> {"merchant": string, "currency": string, "items": [{"name": string, "qty": number,
> "unit_price": number, "line_total": number}], "subtotal": number, "tax": number,
> "tip": number, "total": number}. Write money as decimals like 12.50 (not cents). Include the
> currency symbol you see. Set tip to 0 when no tip or service charge is shown. Copy only what is
> printed; do not invent missing numbers, use null if truly absent.

Note on the model card recipe: it recommends `--chat-template-kwargs '{"enable_thinking": false}'`.
The b11938 `llama-mtmd-cli` build rejects that flag (`invalid argument: --chat-template-kwargs`),
so SnapSplit omits it. With the bundled template the three runs below produced plain JSON with no
thinking block; `--temp 0` is still passed.

Reproduce:

```powershell
uv venv
uv pip install -e . pytest httpx
.venv\Scripts\python.exe scripts\download_model.py
# extract llama-b11938-bin-win-cpu-x64.zip into models\bin\ (see README)
.venv\Scripts\python.exe -m snapsplit            # terminal 1
.venv\Scripts\python.exe scripts\run_examples.py # terminal 2, ~90 s
```

`scripts/run_examples.py` posts each `examples/receipt_*.png` to `/api/extract` and writes
`examples/<name>.json` (HTTP response) and `examples/<name>_raw.txt` (model stdout).

## Summary

| Example | What makes it hard | Model time | Validation after model | Corrections made | Final total |
|---|---|---|---|---|---|
| `receipt_clean.png` | None (baseline) | 26.7 s | No issues | None | USD 12.42 |
| `receipt_blurry.png` | Gaussian blur, low contrast, −2.2° rotation | 27.9 s | `TOTAL_MISMATCH`: items+tax+tip 29.56 vs total 32.56 | Set tip to 3.00 (printed on receipt, model read 0.00) | USD 32.56 |
| `receipt_confusing.png` | Cropped/rotated, crossed-out item, handwritten service charge | 28.0 s | `ITEMS_SUBTOTAL_MISMATCH`: items 17.00 vs subtotal 16.00; `TOTAL_MISMATCH`: 17.20 vs total 18.80 | Removed cancelled Water (1.00); set tip to 1.60 (handwritten "service 10%") | USD 18.80 |

All three runs returned HTTP 200, `currency: "USD"`, and no thinking text. The model read the
printed items, quantities, subtotal, tax and total exactly in all three; its two mistakes were both
outside the clean printed line items (a printed tip on the blurry receipt and handwritten/struck
text on the confusing receipt). The arithmetic validator flagged both mistakes before any split
was shown.

## Example 1 — clean receipt (baseline)

- Image: `examples/receipt_clean.png` — CORNER SHOP, Milk 1×3.00 = 3.00, Bread 2×2.00 = 4.00,
  Eggs 1×4.50 = 4.50, SUBTOTAL 11.50, TAX 0.92, TOTAL 12.42.
- Expected JSON: identical numbers, tip 0.
- Model answer (`examples/receipt_clean_raw.txt`): exact items, subtotal 11.50, tax 0.92, tip 0,
  total 12.42; merchant `CORNER SHOP`; currency `USD`.
- Validation: `[]` (clean).
- Corrections: none.
- Final split (`You` and `Friend`, everything shared; `examples/receipt_clean_final_split.json`):

| Person | Items | Tax | Tip | Total |
|---|---|---|---|---|
| You | 5.75 | 0.46 | 0.00 | **6.21** |
| Friend | 5.75 | 0.46 | 0.00 | **6.21** |
| **Grand total** | **11.50** | **0.92** | **0.00** | **12.42** |

## Example 2 — blurry receipt

- Image: `examples/receipt_blurry.png` — MAMA'S KITCHEN, Jollof Rice 2×6.50 = 13.00,
  Grilled Chicken 1×8.00 = 8.00, Fried Plantain 1×3.50 = 3.50, Soft Drink 2×1.50 = 3.00,
  SUBTOTAL 27.50, TAX 2.06, TIP 3.00, TOTAL 32.56. The image is blurred, washed out and rotated.
- Expected JSON: the four items above, tip 3.00, total 32.56.
- Model answer (`examples/receipt_blurry_raw.txt`): every item, quantity and price correct;
  subtotal 27.50, tax 2.06, **tip 0.00**, total 32.56.
- Validation after model: `TOTAL_MISMATCH` — "Items plus tax and tip come to USD 29.56 but the
  total says USD 32.56." The model trusted the printed total but failed to read the printed tip.
- Correction made in the UI: Tip `0.00` → `3.00`. The warning cleared: 27.50 + 2.06 + 3.00 = 32.56.
- Final split in the browser run: Jollof Rice → You; Grilled Chicken → Friend; Fried Plantain and
  Soft Drink → Everyone (`examples/receipt_blurry_final_split.json`):

| Person | Items | Tax | Tip | Total |
|---|---|---|---|---|
| You | 16.25 (Jollof Rice 13.00 + 1.75 + 1.50) | 1.22 | 1.77 | **19.24** |
| Friend | 11.25 (Grilled Chicken 8.00 + 1.75 + 1.50) | 0.84 | 1.23 | **13.32** |
| **Grand total** | **27.50** | **2.06** | **3.00** | **32.56** |

## Example 3 — confusing receipt (hard case)

- Image: `examples/receipt_confusing.png` — TASTY BITES. Items printed: Rice 5.00, Beans 4.00,
  Grilled Fish 7.00, Water 1.00 with a pen strike-through and a handwritten note "water was
  cancelled". SUBTOTAL 16.00, TAX 1.20, TOTAL 18.80. A handwritten blue note says
  "service 10% = 1.60". The receipt is slightly rotated and cropped so some left labels and right
  digits touch the edge.
- What is on the paper: items that count are Rice, Beans, Grilled Fish = 16.00; tax 1.20; service
  1.60; total 18.80.
- Model answer (`examples/receipt_confusing_raw.txt`): read all four printed lines, **included the
  crossed-out Water 1.00**, copied subtotal 16.00, tax 1.20, tip 0.00, total 18.80.
- Validation after model:
  - `ITEMS_SUBTOTAL_MISMATCH` — items add up to 17.00 but the subtotal says 16.00.
  - `TOTAL_MISMATCH` — items plus tax and tip come to 17.20 but the total says 18.80.
- Corrections made in the UI: removed the Water row; set Tip `0.00` → `1.60`. Both warnings cleared:
  items 16.00, tax 1.20, tip 1.60, total 18.80.
- Final split: Rice → You; Beans → Friend; Grilled Fish → Everyone
  (`examples/receipt_confusing_final_split.json`):

| Person | Items | Tax | Tip | Total |
|---|---|---|---|---|
| You | 8.50 (Rice 5.00 + 3.50) | 0.64 | 0.85 | **9.99** |
| Friend | 7.50 (Beans 4.00 + 3.50) | 0.56 | 0.75 | **8.81** |
| **Grand total** | **16.00** | **1.20** | **1.60** | **18.80** |

### Why this is the tricky case, and what it shows

The model's OCR of the clean printed columns is strong: every printed item, quantity and price is
right on all three receipts, including the blurred one. What it does not do reliably is interpret
non-printed marks. It ignored the strike-through and read the cancelled water as a real line, and it
ignored the handwritten service charge. It also missed a faint printed TIP line on the blurred
receipt.

Both failures are caught by arithmetic the user can check in one glance: the items no longer add
up to the printed subtotal, and items + tax + tip no longer reach the printed total. After the two
edits the receipt reconciles to the cent, and the split totals equal the printed total exactly. That
is the product's core claim: the model does the reading, arithmetic checks the reading, and the user
makes the final call with visible, editable fields.

## Timing

| Run | Wall time (`elapsed_ms` from `/api/extract`) |
|---|---|
| `receipt_clean.png` | 26,725 ms |
| `receipt_blurry.png` | 27,927 ms (browser run: 27.7 s) |
| `receipt_confusing.png` | 28,009 ms (browser run: 33.6 s) |

All runs are CPU-only (4 cores / 8 threads). Roughly 26–34 s per receipt on this laptop; a GPU
build or a smaller `-n` would cut this further. The UI keeps the button disabled and announces
progress while the local model works.

## Files produced by these runs

| File | Contents |
|---|---|
| `examples/receipt_clean.png`, `receipt_blurry.png`, `receipt_confusing.png` | Input images |
| `examples/receipt_*_raw.txt` | Raw stdout from `llama-mtmd-cli` |
| `examples/receipt_*.json` | Saved `/api/extract` response (receipt, issues, raw_text, elapsed_ms) |
| `examples/receipt_*_final_split.json` | `/api/split` response after the corrections above |
