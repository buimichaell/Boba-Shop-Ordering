from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.errors import APIError
from app.services.checkout import create_order
from app.services.order_status import validate_order_status, validate_status_transition
from app.services.pricing import calculate_item_subtotal, calculate_order_total, calculate_unit_price, to_money
from app.services.validation import (
    validate_customization_ids, validate_customization_selection,
    validate_menu_item_availability, validate_order_request, validate_positive_integer,
)


@pytest.mark.parametrize("value, expected", [("2.345", "2.35"), ("2.344", "2.34"), (0, "0.00"), (0.1, "0.10")])
def test_money_rounding(value, expected):
    assert to_money(value) == Decimal(expected)


def test_price_and_total_use_decimal_arithmetic():
    unit = calculate_unit_price("5.75", ["0.75", "0.75"])
    assert unit == Decimal("7.25")
    assert calculate_item_subtotal(unit, 2) == Decimal("14.50")
    assert calculate_order_total(["0.10", "0.20"]) == Decimal("0.30")
    assert calculate_unit_price("5.75") == Decimal("5.75")
    assert calculate_order_total([]) == Decimal("0.00")


@pytest.mark.parametrize("value", [0, -1, True, False, "2", 1.5, None])
def test_nonpositive_or_noninteger_quantity_rejected(value):
    with pytest.raises(ValueError):
        calculate_item_subtotal("5.75", value)


@pytest.mark.parametrize("value", [0, -1, True, False, "1", None, [], {}])
def test_positive_id_validation(value):
    with pytest.raises(APIError) as caught:
        validate_positive_integer(value, "id")
    assert caught.value.status_code == 422
    assert caught.value.details == {"field": "id"}


@pytest.mark.parametrize("body", [None, [], {}, {"items": []}, {"items": {}}, {"items": [None]},
                                     {"items": [{}]}, {"items": [{"menu_item_id": 1, "quantity": False}]}])
def test_order_shape_failures(body):
    with pytest.raises(APIError) as caught:
        validate_order_request(body)
    assert caught.value.status_code == 422


def test_order_normalization_ignores_untrusted_prices_and_allows_no_options():
    assert validate_order_request({"total_price": 0, "items": [
        {"menu_item_id": 1, "quantity": 2, "unit_price": 0, "user_id": 99}
    ]}) == [{"menu_item_id": 1, "quantity": 2, "customization_ids": []}]


@pytest.mark.parametrize("ids", [None, "1", [True], [0], [1, 1], [{}]])
def test_invalid_customization_ids(ids):
    with pytest.raises(APIError) as caught:
        validate_customization_ids(ids)
    assert caught.value.status_code == 422


def test_single_selections_and_distinct_toppings():
    choices = [{"id": 1, "type": "size", "is_available": True},
               {"id": 2, "type": "size", "is_available": True},
               {"id": 3, "type": "topping", "is_available": True},
               {"id": 4, "type": "topping", "is_available": True}]
    assert len(validate_customization_selection([1, 3, 4], choices)) == 3
    assert validate_customization_selection([], choices) == []
    with pytest.raises(APIError, match="Only one size"):
        validate_customization_selection([1, 2], choices)


@pytest.mark.parametrize("requested, options, code, status", [
    ([9], [], "CUSTOMIZATION_NOT_FOUND", 404),
    ([1], [{"id": 1, "type": "ice", "is_available": False}], "CUSTOMIZATION_UNAVAILABLE", 422),
])
def test_missing_or_unavailable_options(requested, options, code, status):
    with pytest.raises(APIError) as caught:
        validate_customization_selection(requested, options)
    assert (caught.value.code, caught.value.status_code) == (code, status)


@pytest.mark.parametrize("item, status", [(None, 404), ({"id": 1, "is_available": False}, 422)])
def test_menu_availability(item, status):
    with pytest.raises(APIError) as caught:
        validate_menu_item_availability(item)
    assert caught.value.status_code == status


@pytest.mark.parametrize("current, target", [("pending", "preparing"), ("pending", "cancelled"),
    ("preparing", "ready"), ("preparing", "cancelled"), ("ready", "completed"), ("cancelled", "cancelled")])
def test_permitted_transitions(current, target):
    assert validate_status_transition(current, target) == target


@pytest.mark.parametrize("current, target", [("pending", "ready"), ("ready", "pending"),
    ("completed", "cancelled"), ("cancelled", "preparing")])
def test_rejected_transitions(current, target):
    with pytest.raises(APIError) as caught:
        validate_status_transition(current, target)
    assert caught.value.status_code == 409


@pytest.mark.parametrize("value", [None, [], "unknown", 1])
def test_invalid_status(value):
    with pytest.raises(APIError) as caught:
        validate_order_status(value)
    assert caught.value.status_code == 422


def test_checkout_refuses_to_take_ownership_of_an_existing_transaction():
    db = SimpleNamespace(in_transaction=True)
    with pytest.raises(RuntimeError, match="active transaction"):
        create_order(db, 1, {"items": [{"menu_item_id": 1, "quantity": 1}]})
