import pytest

from snapsplit.split import SplitError, split_bill


def item(name, cents):
    return {"name": name, "line_total_cents": cents}


def totals(result):
    return [p["total_cents"] for p in result["people"]]


def shares(result, field):
    return [p[field] for p in result["people"]]


def test_equal_three_way():
    result = split_bill(["A", "B", "C"], [item("Coffee", 1000)], None, 0, 0)
    assert totals(result) == [334, 333, 333]
    assert result["grand_total_cents"] == 1000
    assert result["people"][0]["items"] == [{"name": "Coffee", "amount_cents": 334}]


def test_item_shares():
    result = split_bill(
        ["A", "B", "C"],
        [item("Pizza", 1200), item("Soda", 500)],
        [[0, 1], [2]],
        0,
        0,
    )
    assert totals(result) == [600, 600, 500]
    assert result["grand_total_cents"] == 1700
    assert result["people"][2]["items"] == [{"name": "Soda", "amount_cents": 500}]
    assert result["unassigned_warnings"] == []


def test_proportional_tax():
    result = split_bill(
        ["A", "B"],
        [item("A meal", 300), item("B meal", 700)],
        [[0], [1]],
        100,
        0,
    )
    assert shares(result, "items_subtotal_cents") == [300, 700]
    assert shares(result, "tax_share_cents") == [30, 70]
    assert totals(result) == [330, 770]
    assert result["grand_total_cents"] == 1100


def test_tax_rounding_exact():
    result = split_bill(
        ["A", "B", "C"],
        [item("A", 1), item("B", 1), item("C", 1)],
        [[0], [1], [2]],
        100,
        0,
    )
    assert shares(result, "tax_share_cents") == [34, 33, 33]
    assert totals(result) == [35, 34, 34]
    assert result["grand_total_cents"] == 103


def test_tip_allocated_proportionally():
    result = split_bill(
        ["A", "B"],
        [item("A meal", 300), item("B meal", 700)],
        [[0], [1]],
        0,
        200,
    )
    assert shares(result, "tip_share_cents") == [60, 140]
    assert totals(result) == [360, 840]


def test_unassigned_item_shared_and_warned():
    result = split_bill(["A", "B", "C"], [item("Coffee", 1000)], [[]], 0, 0)
    assert len(result["unassigned_warnings"]) == 1
    assert totals(result) == [334, 333, 333]


def test_missing_assignments_shared():
    result = split_bill(["A", "B"], [item("Coffee", 1000)], None, 0, 0)
    assert totals(result) == [500, 500]
    assert result["unassigned_warnings"] == []


def test_zero_items_total_but_tax():
    result = split_bill(["A", "B"], [item("Freebie", 0)], [[0], [1]], 100, 0)
    assert shares(result, "tax_share_cents") == [50, 50]
    assert totals(result) == [50, 50]
    assert result["grand_total_cents"] == 100


def test_person_assigned_nothing():
    result = split_bill(
        ["A", "B", "C"], [item("Pizza", 1201), item("Soda", 500)], [[0, 1], [2]], 0, 0
    )
    assert result["people"][2]["items_subtotal_cents"] == 500
    assert result["grand_total_cents"] == 1701
    assert sum(totals(result)) == 1701


def test_one_person_owes_everything():
    result = split_bill(["Solo"], [item("Pizza", 1200)], [[0]], 100, 50)
    assert totals(result) == [1350]
    assert result["people"][0]["items"] == [{"name": "Pizza", "amount_cents": 1200}]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"people": [], "items": [item("X", 100)]},
        {"people": [f"P{i}" for i in range(21)], "items": [item("X", 100)]},
        {"people": ["A", "a"], "items": [item("X", 100)]},
        {"people": [" A ", "A"], "items": [item("X", 100)]},
        {"people": ["  "], "items": [item("X", 100)]},
        {"people": ["x" * 41], "items": [item("X", 100)]},
        {"people": ["A"], "items": []},
        {"people": ["A"], "items": [item("X", 100)], "tax_cents": -1},
        {"people": ["A"], "items": [item("X", 100)], "tip_cents": -1},
        {"people": ["A"], "items": [item("X", 100)], "assignments": [[3]]},
        {"people": ["A"], "items": [item("X", -100)]},
        {"people": ["A"], "items": [item("", 100)]},
        {"people": ["A"], "items": [item("x" * 121, 100)]},
        {"people": ["A"], "items": [item("X", 10_000_001)]},
        {"people": ["A"], "items": [item("X", True)]},
        {"people": ["A"], "items": [item("X", 100)], "tax_cents": 10_000_001},
        {"people": ["A"], "items": "nope"},
        {"people": ["A"], "items": [item("X", 100)], "assignments": [[0, 0]]},
    ],
)
def test_rejects(kwargs):
    people = kwargs.pop("people")
    items = kwargs.pop("items")
    assignments = kwargs.pop("assignments", None)
    tax = kwargs.pop("tax_cents", 0)
    tip = kwargs.pop("tip_cents", 0)
    with pytest.raises(SplitError) as exc:
        split_bill(people, items, assignments, tax, tip)
    assert str(exc.value)


def test_sum_invariant():
    cases = [
        (["A", "B", "C"], [item("a", 999), item("b", 1), item("c", 4567)], [[0, 1, 2], [1], None], 837, 413),
        (["A"], [item("a", 1)], [[0]], 1, 1),
        (["A", "B", "C", "D"], [item("a", 7), item("b", 7)], [[0, 1], [2, 3]], 3, 5),
        (["A", "B"], [item("a", 0), item("b", 0)], [[0], [1]], 99, 1),
    ]
    for people, items, assignments, tax, tip in cases:
        result = split_bill(people, items, assignments, tax, tip)
        expected = sum(i["line_total_cents"] for i in items) + tax + tip
        assert sum(totals(result)) == expected
        assert result["grand_total_cents"] == expected
        for person in result["people"]:
            assert person["total_cents"] >= 0
            assert person["total_cents"] == (
                person["items_subtotal_cents"] + person["tax_share_cents"] + person["tip_share_cents"]
            )
            assert person["items_subtotal_cents"] == sum(line["amount_cents"] for line in person["items"])

def test_split_allows_amounts_up_to_design_limit():
    result = split_bill(["A"], [item("Laptop", 1_000_001)], [[0]], 0, 0)
    assert result["grand_total_cents"] == 1_000_001
    result = split_bill(["A"], [item("Laptop", 9_999_999)], [[0]], 10_000_000, 10_000_000)
    assert result["grand_total_cents"] == 29_999_999
    with pytest.raises(SplitError):
        split_bill(["A"], [item("Gold", 10_000_001)], [[0]], 0, 0)
    with pytest.raises(SplitError):
        split_bill(["A"], [item("Gold", 100)], [[0]], 10_000_001, 0)
