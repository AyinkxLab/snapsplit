from snapsplit.validate import validate_receipt


def receipt(**over):
    base = {
        "merchant": "Corner Shop",
        "currency": "$",
        "items": [
            {"name": "Milk", "qty": 1, "unit_price_cents": 300, "line_total_cents": 300},
            {"name": "Bread", "qty": 2, "unit_price_cents": 200, "line_total_cents": 400},
        ],
        "subtotal_cents": 700,
        "tax_cents": 70,
        "tip_cents": 0,
        "total_cents": 770,
    }
    base.update(over)
    return base


def codes(receipt_data):
    return [issue["code"] for issue in validate_receipt(receipt_data)]


def test_clean():
    assert validate_receipt(receipt()) == []


def test_empty_receipt():
    assert "EMPTY_RECEIPT" in codes(receipt(items=[]))
    assert "EMPTY_RECEIPT" in codes(receipt(total_cents=0))
    assert "EMPTY_RECEIPT" in codes(receipt(total_cents=None))
    issue = [i for i in validate_receipt(receipt(items=[])) if i["code"] == "EMPTY_RECEIPT"][0]
    assert issue["severity"] == "error"


def test_item_line_mismatch():
    items = [dict(i) for i in receipt()["items"]]
    items[1]["line_total_cents"] = 300
    issues = validate_receipt(receipt(items=items, subtotal_cents=600, total_cents=670))
    found = [i for i in issues if i["code"] == "ITEM_LINE_MISMATCH"]
    assert len(found) == 1
    assert found[0]["item_index"] == 1
    assert found[0]["severity"] == "warning"


def test_item_line_within_one_cent_ok():
    items = [{"name": "X", "qty": 3, "unit_price_cents": 333, "line_total_cents": 1000}]
    issues = validate_receipt(
        receipt(items=items, subtotal_cents=1000, tax_cents=0, total_cents=1000)
    )
    assert issues == []


def test_subtotal_mismatch():
    issues = validate_receipt(receipt(subtotal_cents=600, total_cents=670))
    assert [i["code"] for i in issues] == ["ITEMS_SUBTOTAL_MISMATCH"]


def test_total_mismatch_with_subtotal():
    issues = validate_receipt(receipt(total_cents=800))
    assert [i["code"] for i in issues] == ["TOTAL_MISMATCH"]


def test_total_mismatch_without_subtotal():
    issues = validate_receipt(receipt(subtotal_cents=None, total_cents=900))
    assert "TOTAL_MISMATCH" in [i["code"] for i in issues]
    assert "ITEMS_SUBTOTAL_MISMATCH" not in [i["code"] for i in issues]


def test_total_matches_without_subtotal():
    assert validate_receipt(receipt(subtotal_cents=None, total_cents=770)) == []
    assert validate_receipt(receipt(subtotal_cents=0, total_cents=770)) == []


def test_missing_total_no_total_mismatch():
    issues = validate_receipt(receipt(total_cents=None))
    assert "TOTAL_MISMATCH" not in [i["code"] for i in issues]
    assert "EMPTY_RECEIPT" in [i["code"] for i in issues]


def test_suspicious_amount():
    items = [dict(i) for i in receipt()["items"]]
    items[0]["line_total_cents"] = -100
    items[0]["unit_price_cents"] = -100
    assert any(i["code"] == "SUSPICIOUS_AMOUNT" for i in validate_receipt(receipt(items=items)))
    items = [{"name": "Gold", "qty": 1, "unit_price_cents": 10_000_001, "line_total_cents": 10_000_001}]
    assert "SUSPICIOUS_AMOUNT" in [
        i["code"] for i in validate_receipt(receipt(items=items, subtotal_cents=None, total_cents=None))
    ]


def test_tax_tip_total_check_uses_tip():
    assert validate_receipt(receipt(tip_cents=30, total_cents=800)) == []
    issues = validate_receipt(receipt(tip_cents=30, total_cents=770))
    assert [i["code"] for i in issues] == ["TOTAL_MISMATCH"]

def test_extreme_and_wrong_shapes_do_not_crash():
    items = [{"name": "X", "qty": 10**400, "unit_price_cents": 1, "line_total_cents": 1}]
    issues = validate_receipt({"items": items, "tax_cents": 0, "tip_cents": 0, "subtotal_cents": None, "total_cents": 1})
    assert isinstance(issues, list)
    assert isinstance(validate_receipt({"items": "nope", "total_cents": "abc"}), list)
    assert isinstance(validate_receipt("not a dict"), list)
    assert isinstance(validate_receipt({"items": [None, 3], "total_cents": 500}), list)
