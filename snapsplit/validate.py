"""Arithmetic checks on a normalised receipt. Issues, not exceptions."""

from __future__ import annotations

ITEM_LINE_TOLERANCE = 1
TOTAL_TOLERANCE = 2
MAX_CENTS = 10_000_000


def _issue(code: str, severity: str, message: str, item_index: int | None = None) -> dict:
    issue = {"code": code, "severity": severity, "message": message}
    if item_index is not None:
        issue["item_index"] = item_index
    return issue


def _num(value) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return value


def validate_receipt(receipt: dict) -> list[dict]:
    if not isinstance(receipt, dict):
        receipt = {}
    raw_items = receipt.get("items")
    items = [item for item in raw_items if isinstance(item, dict)] if isinstance(raw_items, list) else []
    tax = _num(receipt.get("tax_cents") or 0)
    tip = _num(receipt.get("tip_cents") or 0)
    subtotal = receipt.get("subtotal_cents")
    subtotal = None if subtotal is None else _num(subtotal)
    total = receipt.get("total_cents")
    total = None if total is None else _num(total)
    issues: list[dict] = []

    if not items:
        issues.append(_issue("EMPTY_RECEIPT", "error", "No line items were found on the receipt."))
    if total is None or total <= 0:
        issues.append(
            _issue("EMPTY_RECEIPT", "error", "No positive receipt total was found; check the total.")
        )

    item_sum = 0
    for index, item in enumerate(items):
        qty = item.get("qty", 1)
        unit = _num(item.get("unit_price_cents", 0) or 0)
        line = _num(item.get("line_total_cents", 0) or 0)
        item_sum += line

        try:
            expected_line = float(qty) * unit
        except (TypeError, ValueError, OverflowError):
            expected_line = unit
        if abs(expected_line - line) > ITEM_LINE_TOLERANCE:
            issues.append(
                _issue(
                    "ITEM_LINE_MISMATCH",
                    "warning",
                    f"'{item.get('name', 'Item')}': {qty} x {unit / 100:.2f} does not equal "
                    f"the line total {line / 100:.2f}.",
                    index,
                )
            )

        for label, value in (("unit price", unit), ("line total", line)):
            if value < 0 or value > MAX_CENTS:
                issues.append(
                    _issue(
                        "SUSPICIOUS_AMOUNT",
                        "warning",
                        f"'{item.get('name', 'Item')}': {label} {value / 100:.2f} looks wrong.",
                        index,
                    )
                )

    for label, value in (("subtotal", subtotal), ("tax", tax), ("tip", tip), ("total", total)):
        if value is not None and (value < 0 or value > MAX_CENTS):
            issues.append(
                _issue("SUSPICIOUS_AMOUNT", "warning", f"The {label} {value / 100:.2f} looks wrong.")
            )

    has_subtotal = subtotal is not None and subtotal > 0
    if has_subtotal and abs(item_sum - subtotal) > TOTAL_TOLERANCE:
        issues.append(
            _issue(
                "ITEMS_SUBTOTAL_MISMATCH",
                "warning",
                f"Items add up to {item_sum / 100:.2f} but the subtotal says {subtotal / 100:.2f}.",
            )
        )

    if total is not None:
        expected_total = (subtotal if has_subtotal else item_sum) + tax + tip
        if abs(expected_total - total) > TOTAL_TOLERANCE:
            issues.append(
                _issue(
                    "TOTAL_MISMATCH",
                    "warning",
                    f"Items plus tax and tip come to {expected_total / 100:.2f} "
                    f"but the total says {total / 100:.2f}.",
                )
            )

    return issues
