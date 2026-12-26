import pytest

from snapsplit.receipt import (
    extract_json_object,
    normalize_receipt,
    parse_money_cents,
    parse_receipt,
)


def test_money_strings():
    assert parse_money_cents("$1,234.50") == 123450
    assert parse_money_cents("12.5") == 1250
    assert parse_money_cents(12.5) == 1250
    assert parse_money_cents("0.29") == 29  # float trap
    assert parse_money_cents("₦2,000") == 200000
    assert parse_money_cents("-3.00") == -300


def test_money_edge_cases():
    assert parse_money_cents(None) is None
    assert parse_money_cents("free") is None
    assert parse_money_cents(True) is None
    assert parse_money_cents(0) == 0
    assert parse_money_cents("12,50") == 1250
    assert parse_money_cents("1.234,50") == 123450
    assert parse_money_cents("(3.00)") == -300
    assert parse_money_cents("$ 1,234.50") == 123450
    assert parse_money_cents("3.005") == 301  # half-up


def test_extract_json_from_fence_and_prose():
    raw = 'Sure! Here is the receipt:\n```json\n{"merchant": "A", "items": []}\n```\nDone.'
    assert extract_json_object(raw)["merchant"] == "A"
    assert extract_json_object('{"merchant": "A", "note": "x { y", "total": 1}')["total"] == 1
    assert extract_json_object("no json here") is None
    assert extract_json_object("[1, 2, 3]") is None
    assert extract_json_object('{"a": 1} and {"b": 2}') == {"a": 1}
    assert extract_json_object('oops {not json} then {"merchant": "B"}') == {"merchant": "B"}


def test_parse_receipt_defaults():
    raw = (
        '```json\n{"merchant": "Corner Shop", "items": '
        '[{"name": "Milk", "unit_price": "3.00"}, {"name": "Bread", "qty": 2, "unit_price": 2}], '
        '"tax": "0.92", "total": "12.42"}\n```'
    )
    receipt = parse_receipt(raw)
    assert receipt["currency"] == "$"
    assert receipt["tip_cents"] == 0
    assert receipt["tax_cents"] == 92
    assert receipt["total_cents"] == 1242
    assert receipt["subtotal_cents"] is None
    assert receipt["items"][0]["qty"] == 1
    assert receipt["items"][0]["line_total_cents"] == 300
    assert receipt["items"][0]["unit_price_cents"] == 300
    assert receipt["items"][1]["qty"] == 2
    assert receipt["items"][1]["line_total_cents"] == 400


def test_parse_receipt_garbage_raises():
    with pytest.raises(ValueError):
        parse_receipt("the model said nothing useful")
    with pytest.raises(ValueError):
        parse_receipt("[1, 2, 3]")


def test_item_without_price_is_kept():
    receipt = parse_receipt('{"items": [{"name": "Mystery"}, "not a dict"]}')
    assert len(receipt["items"]) == 1
    assert receipt["items"][0]["name"] == "Mystery"
    assert receipt["items"][0]["line_total_cents"] == 0
    assert receipt["merchant"] == "Unknown"


def test_non_dict_items_and_wrong_shapes_do_not_crash():
    assert normalize_receipt({"items": "nope"})["items"] == []
    assert normalize_receipt({"items": [{"qty": "two", "line_total": "5.00"}]})["items"][0]["qty"] == 1
    assert normalize_receipt({})["total_cents"] is None
    assert normalize_receipt({"subtotal": "12,50"})["subtotal_cents"] == 1250
    assert normalize_receipt({"items": [{"qty": 3, "unit_price": "1.00"}]})["items"][0]["line_total_cents"] == 300
    assert normalize_receipt({"items": [{"qty": 2, "line_total": "3.00"}]})["items"][0]["unit_price_cents"] == 150
    assert normalize_receipt({"items": [{"qty": 1.5, "unit_price": 2}]})["items"][0]["line_total_cents"] == 300
    assert normalize_receipt({"currency": None})["currency"] == "$"

def test_extreme_numeric_values_do_not_crash():
    assert parse_money_cents("1e1000000") is None
    assert parse_money_cents("1E+999999999") is None
    assert parse_money_cents("9" * 5000) is None
    receipt = normalize_receipt({"items": [{"name": "X", "qty": "1e1000", "line_total": 1}], "total": 1})
    assert receipt["items"][0]["qty"] == 1
    receipt = normalize_receipt({"items": [{"name": "X", "qty": 2, "unit_price": "1e1000000", "line_total": 1}]})
    assert receipt["items"][0]["qty"] == 2


def test_decimal_comma_with_one_digit():
    assert parse_money_cents("12,5") == 1250
    assert parse_money_cents("1,234") == 123400
    assert parse_money_cents("1.234,5") == 123450
