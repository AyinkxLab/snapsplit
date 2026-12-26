"""Split a bill across people in exact integer cents."""

from __future__ import annotations

MAX_ITEM_CENTS = 10_000_000
MAX_POOL_CENTS = 10_000_000


class SplitError(ValueError):
    """Raised when split input is invalid."""


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _allocate(pool: int, weights: list[int]) -> list[int]:
    """Largest-remainder allocation of `pool` cents by `weights`; sums to pool."""
    n = len(weights)
    if pool == 0:
        return [0] * n
    total_weight = sum(weights)
    if total_weight <= 0:
        weights = [1] * n
        total_weight = n
    shares = [pool * w // total_weight for w in weights]
    remainders = [pool * w % total_weight for w in weights]
    leftover = pool - sum(shares)
    order = sorted(range(n), key=lambda i: (-remainders[i], i))
    for i in order[:leftover]:
        shares[i] += 1
    return shares


def split_bill(
    people: list[str],
    items: list[dict],
    assignments: list[list[int]] | None,
    tax_cents: int,
    tip_cents: int,
) -> dict:
    if not isinstance(people, (list, tuple)) or not (1 <= len(people) <= 20):
        raise SplitError("Provide between 1 and 20 people.")
    names: list[str] = []
    seen: set[str] = set()
    for raw in people:
        if not isinstance(raw, str):
            raise SplitError("Each person's name must be text.")
        name = raw.strip()
        if not name:
            raise SplitError("Person names cannot be blank.")
        if len(name) > 40:
            raise SplitError(f"Name '{name[:20]}…' is longer than 40 characters.")
        key = name.casefold()
        if key in seen:
            raise SplitError(f"Duplicate person name: '{name}'.")
        seen.add(key)
        names.append(name)

    if not isinstance(items, (list, tuple)) or not items:
        raise SplitError("There are no items to split.")
    clean_items: list[tuple[str, int]] = []
    for index, raw in enumerate(items):
        if not isinstance(raw, dict):
            raise SplitError(f"Item {index + 1} is not a valid item.")
        name = raw.get("name")
        if not isinstance(name, str) or not name.strip():
            raise SplitError(f"Item {index + 1} needs a name.")
        name = name.strip()
        if len(name) > 120:
            raise SplitError(f"Item {index + 1} name is longer than 120 characters.")
        amount = raw.get("line_total_cents")
        if not _is_int(amount) or not (0 <= amount <= MAX_ITEM_CENTS):
            raise SplitError(
                f"Item '{name}' must have a line total between 0 and {MAX_ITEM_CENTS / 100:.2f}."
            )
        clean_items.append((name, amount))

    for label, value in (("tax", tax_cents), ("tip", tip_cents)):
        if not _is_int(value) or not (0 <= value <= MAX_POOL_CENTS):
            raise SplitError(f"{label.title()} must be between 0 and {MAX_POOL_CENTS / 100:.2f}.")

    if assignments is not None and not isinstance(assignments, (list, tuple)):
        raise SplitError("Assignments must be a list.")

    n = len(names)
    item_assignees: list[list[int]] = []
    warnings: list[str] = []
    for index, (name, _amount) in enumerate(clean_items):
        chosen: list[int] | None = None
        if assignments is not None and index < len(assignments):
            raw_choice = assignments[index]
            if raw_choice is not None:
                if not isinstance(raw_choice, (list, tuple)):
                    raise SplitError(f"Assignment for '{name}' must be a list of people.")
                if len(raw_choice) == 0:
                    warnings.append(
                        f"'{name}' had nobody assigned, so it was split equally among everyone."
                    )
                else:
                    picked: list[int] = []
                    for person_index in raw_choice:
                        if not _is_int(person_index) or not (0 <= person_index < n):
                            raise SplitError(f"Assignment for '{name}' refers to an unknown person.")
                        if person_index in picked:
                            raise SplitError(f"Assignment for '{name}' lists the same person twice.")
                        picked.append(person_index)
                    chosen = picked
        item_assignees.append(chosen if chosen is not None else list(range(n)))

    person_items: list[list[dict]] = [[] for _ in names]
    person_subtotals = [0] * n
    for (name, amount), assignees in zip(clean_items, item_assignees):
        count = len(assignees)
        base, remainder = divmod(amount, count)
        for position, person_index in enumerate(assignees):
            share = base + (1 if position < remainder else 0)
            person_items[person_index].append({"name": name, "amount_cents": share})
            person_subtotals[person_index] += share

    tax_shares = _allocate(tax_cents, person_subtotals)
    tip_shares = _allocate(tip_cents, person_subtotals)

    people_result = []
    for i, name in enumerate(names):
        total = person_subtotals[i] + tax_shares[i] + tip_shares[i]
        people_result.append(
            {
                "name": name,
                "items": person_items[i],
                "items_subtotal_cents": person_subtotals[i],
                "tax_share_cents": tax_shares[i],
                "tip_share_cents": tip_shares[i],
                "total_cents": total,
            }
        )

    grand_total = sum(amount for _name, amount in clean_items) + tax_cents + tip_cents
    return {
        "people": people_result,
        "grand_total_cents": grand_total,
        "unassigned_warnings": warnings,
    }
