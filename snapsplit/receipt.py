"""Turn raw model text into a normalised receipt dict (all money in integer cents)."""

from __future__ import annotations

import json
import re
from decimal import Decimal, DecimalException, InvalidOperation, ROUND_HALF_UP

_CURRENCY_CHARS = "$€£¥₦#"
_CENT = Decimal("0.01")


def parse_money_cents(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value * 100 if abs(value) <= 10**13 else None
    text = str(value).strip()
    if not text:
        return None

    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    if text.startswith("-"):
        negative = True
        text = text[1:].strip()
    elif text.startswith("+"):
        text = text[1:].strip()
    for ch in _CURRENCY_CHARS:
        text = text.replace(ch, "")
    text = text.replace(" ", "").replace("\u00a0", "")
    if not text:
        return None

    if "." in text and "," in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        if re.fullmatch(r"\d+,\d{1,2}", text):
            text = text.replace(",", ".")
        else:
            text = text.replace(",", "")

    try:
        amount = Decimal(text)
        if not amount.is_finite() or amount.adjusted() > 15:
            return None
        cents = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except (InvalidOperation, DecimalException, OverflowError, ValueError):
        return None
    return -cents if negative else cents


def extract_json_object(raw: str) -> dict | None:
    if not isinstance(raw, str):
        return None
    for start, ch in enumerate(raw):
        if ch != "{":
            continue
        depth = 0
        in_string = False
        escape = False
        for i in range(start, len(raw)):
            c = raw[i]
            if in_string:
                if escape:
                    escape = False
                elif c == "\\":
                    escape = True
                elif c == '"':
                    in_string = False
                continue
            if c == '"':
                in_string = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    try:
                        candidate = json.loads(raw[start : i + 1])
                    except (ValueError, TypeError):
                        break
                    if isinstance(candidate, dict):
                        return candidate
                    break
    return None


def _qty(value) -> tuple[Decimal, int | float]:
    if value is None or isinstance(value, bool):
        d = Decimal("1")
    else:
        try:
            d = Decimal(str(value).strip())
            if not d.is_finite() or d <= 0 or d > 999:
                d = Decimal("1")
        except (InvalidOperation, DecimalException, ValueError):
            d = Decimal("1")
    number = int(d) if d == d.to_integral_value() else float(d)
    return d, number


def normalize_receipt(data: dict) -> dict:
    if not isinstance(data, dict):
        data = {}

    raw_items = data.get("items")
    items: list[dict] = []
    if isinstance(raw_items, list):
        for raw_item in raw_items:
            if not isinstance(raw_item, dict):
                continue
            qty_dec, qty_num = _qty(raw_item.get("qty"))
            unit = parse_money_cents(raw_item.get("unit_price"))
            line = parse_money_cents(raw_item.get("line_total"))
            if unit is None and line is None:
                unit, line = 0, 0
            elif line is None:
                try:
                    line = int((qty_dec * unit).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                except (InvalidOperation, DecimalException, OverflowError):
                    line = 0
            elif unit is None:
                try:
                    per = Decimal(line) / qty_dec
                    unit = int(per.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
                except (InvalidOperation, DecimalException, OverflowError):
                    unit = 0
            name = str(raw_item.get("name") or "").strip() or f"Item {len(items) + 1}"
            items.append(
                {
                    "name": name,
                    "qty": qty_num,
                    "unit_price_cents": unit,
                    "line_total_cents": line,
                }
            )

    merchant = str(data.get("merchant") or "").strip() or "Unknown"
    currency = str(data.get("currency") or "").strip() or "$"

    return {
        "merchant": merchant,
        "currency": currency,
        "items": items,
        "subtotal_cents": parse_money_cents(data.get("subtotal")),
        "tax_cents": parse_money_cents(data.get("tax")) or 0,
        "tip_cents": parse_money_cents(data.get("tip")) or 0,
        "total_cents": parse_money_cents(data.get("total")),
    }


def parse_receipt(raw: str) -> dict:
    data = extract_json_object(raw)
    if data is None:
        raise ValueError("model output contained no JSON object")
    return normalize_receipt(data)
