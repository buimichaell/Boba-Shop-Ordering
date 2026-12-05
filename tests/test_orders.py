from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from flask.testing import FlaskClient
import pytest
from werkzeug.test import TestResponse

if TYPE_CHECKING:
    from conftest import TestDatabase, TokenFactory


ORDERS = "/api/v1/orders"
Headers = dict[str, str]
Auth = dict[str, Headers]


def line(
    menu_item_id: int = 1, quantity: int = 1, customization_ids: tuple[int, ...] = (1, 3, 4),
) -> dict[str, object]:
    return {
        "menu_item_id": menu_item_id,
        "quantity": quantity,
        "customization_ids": list(customization_ids),
    }


def create_order(client: FlaskClient, headers: Headers) -> str:
    response = client.post(ORDERS, json={"items": [line()]}, headers=headers)
    assert response.status_code == 201
    return response.headers["Location"]


def update_status(
    client: FlaskClient, location: str, status: str, headers: Headers,
) -> TestResponse:
    return client.patch(f"{location}/status", json={"status": status}, headers=headers)


def assert_error(response: TestResponse, status: int) -> None:
    assert response.status_code == status, response.get_json()
    error = response.json["error"]
    assert error["code"]
    assert error["message"]


def test_create_fetch_and_keep_price_snapshots(
    client: FlaskClient, auth: Auth, db: TestDatabase,
) -> None:
    response = client.post(
        ORDERS,
        json={"items": [line(1, 2, (2, 3, 4, 5)), line(2, 1, (1, 3, 4))]},
        headers=auth["customer"],
    )
    assert response.status_code == 201
    order = response.json["data"]
    location = response.headers["Location"]
    assert location == f"{ORDERS}/{order['id']}"
    assert order["user_id"] == 1
    assert order["status"] == "pending"
    assert order["total_price"] == "18.80"
    first, second = order["items"]
    assert (first["menu_item_id"], first["quantity"], first["unit_price"], first["line_total"]) == (
        1, 2, "5.35", "12.70",
    )
    assert (second["menu_item_id"], second["quantity"], second["unit_price"], second["line_total"]) == (
        2, 1, "6.10", "6.10",
    )
    assert {row["customization_id"]: row["price_at_order"] for row in first["customizations"]} == {
        2: "0.65", 3: "0.00", 4: "0.00", 5: "0.35",
    }
    assert {row["customization_id"]: row["price_at_order"] for row in second["customizations"]} == {
        1: "0.00", 3: "0.00", 4: "0.00",
    }
    assert db.order_counts() == (1, 2, 7)

    db.execute("UPDATE menu_items SET price = %s, is_available = FALSE WHERE id = 1", (Decimal("9.95"),))
    db.execute("UPDATE customizations SET extra_price = %s WHERE id = 2", (Decimal("2.20"),))
    saved = client.get(location, headers=auth["customer"])
    assert saved.status_code == 200
    assert saved.json["data"] == order


def test_maximum_lines_quantity_and_toppings(client: FlaskClient, auth: Auth) -> None:
    full_line = line(quantity=20, customization_ids=(1, 3, 4, 5, 7, 8, 9, 10))
    response = client.post(ORDERS, json={"items": [full_line] * 20}, headers=auth["customer"])
    assert response.status_code == 201
    order = response.json["data"]
    assert order["total_price"] == "3080.00"
    assert len(order["items"]) == 20
    assert {item["line_total"] for item in order["items"]} == {"154.00"}


@pytest.mark.parametrize(
    ("body", "status"),
    [
        pytest.param([], 400, id="body-is-not-an-object"),
        pytest.param({}, 400, id="items-missing"),
        pytest.param({"items": {}}, 400, id="items-is-not-an-array"),
        pytest.param({"items": []}, 400, id="no-lines"),
        pytest.param({"items": [line()] * 21}, 400, id="too-many-lines"),
        pytest.param({"items": ["drink"]}, 400, id="invalid-line"),
        pytest.param({"items": [{"menu_item_id": 1}]}, 400, id="missing-quantity"),
        pytest.param({"items": [line()], "user_id": 2}, 400, id="spoofed-user"),
        pytest.param({"items": [line()], "total_price": "1.00"}, 400, id="spoofed-total"),
        pytest.param({"items": [{**line(), "unit_price": "1.00"}]}, 400, id="spoofed-unit-price"),
        pytest.param({"items": [{**line(), "menu_item_id": True}]}, 400, id="boolean-menu-item"),
        pytest.param({"items": [line(menu_item_id=999)]}, 400, id="unknown-menu-item"),
        pytest.param({"items": [line(menu_item_id=3)]}, 409, id="unavailable-menu-item"),
        pytest.param({"items": [line(quantity=0)]}, 400, id="zero-quantity"),
        pytest.param({"items": [line(quantity=21)]}, 400, id="excess-quantity"),
        pytest.param({"items": [{**line(), "quantity": False}]}, 400, id="boolean-quantity"),
        pytest.param({"items": [{**line(), "quantity": 1.5}]}, 400, id="fractional-quantity"),
        pytest.param({"items": [{**line(), "quantity": "1"}]}, 400, id="string-quantity"),
        pytest.param({"items": [{**line(), "customization_ids": "134"}]}, 400, id="options-is-not-an-array"),
        pytest.param({"items": [{**line(), "customization_ids": None}]}, 400, id="null-option-ids"),
        pytest.param({"items": [line(customization_ids=(1, 1, 3, 4))]}, 400, id="duplicate-option-id"),
        pytest.param({"items": [{**line(), "customization_ids": [True, 3, 4]}]}, 400, id="boolean-option-id"),
        pytest.param({"items": [line(customization_ids=(1, 3, 4, 999))]}, 400, id="unknown-option"),
        pytest.param({"items": [line(customization_ids=(1, 3, 4, 6))]}, 409, id="unavailable-option"),
        pytest.param({"items": [line(customization_ids=(5, 7, 8, 9, 10, 11))]}, 400, id="six-toppings"),
        pytest.param({"items": [line(customization_ids=(1, 2, 3, 4))]}, 400, id="repeated-required-type"),
        pytest.param(
            {"items": [line(customization_ids=(1, 3, 4, 5, 7, 8, 9, 10, 11))]},
            400,
            id="too-many-toppings",
        ),
    ],
)
def test_create_rejects_invalid_order(
    client: FlaskClient, auth: Auth, db: TestDatabase, body: object, status: int,
) -> None:
    assert_error(client.post(ORDERS, json=body, headers=auth["customer"]), status)
    assert db.order_counts() == (0, 0, 0)


def test_order_list_is_scoped_filtered_and_paginated(client: FlaskClient, auth: Auth) -> None:
    first = create_order(client, auth["customer"])
    other = create_order(client, auth["other_customer"])
    latest = create_order(client, auth["customer"])
    assert update_status(client, first, "cancelled", auth["customer"]).status_code == 200

    response = client.get(f"{ORDERS}?per_page=1", headers=auth["customer"])
    assert response.status_code == 200
    assert [f"{ORDERS}/{row['id']}" for row in response.json["data"]] == [latest]
    assert response.json["pagination"] == {"page": 1, "per_page": 1, "total": 2, "total_pages": 2}

    second = client.get(f"{ORDERS}?per_page=1&page=2", headers=auth["customer"])
    assert [f"{ORDERS}/{row['id']}" for row in second.json["data"]] == [first]

    beyond = client.get(f"{ORDERS}?per_page=1&page=3", headers=auth["customer"])
    assert beyond.status_code == 200
    assert beyond.json["data"] == []

    response = client.get(f"{ORDERS}?status=pending", headers=auth["admin"])
    assert response.status_code == 200
    assert [f"{ORDERS}/{row['id']}" for row in response.json["data"]] == [latest, other]
    assert response.json["pagination"]["total"] == 2
    staff = client.get(ORDERS, headers=auth["admin"])
    assert [f"{ORDERS}/{row['id']}" for row in staff.json["data"]] == [latest, other, first]
    assert all(row["total_price"] == "5.35" for row in staff.json["data"])

    cancelled = client.get(f"{ORDERS}?status=cancelled", headers=auth["other_customer"])
    assert cancelled.json["data"] == []
    assert cancelled.json["pagination"]["total"] == 0


@pytest.mark.parametrize("query", ["status=delivered", "status=", "page=0", "per_page=101", "page=abc"])
def test_list_rejects_invalid_query(client: FlaskClient, auth: Auth, query: str) -> None:
    assert_error(client.get(f"{ORDERS}?{query}", headers=auth["customer"]), 400)


def test_orders_require_authentication_and_enforce_ownership(
    client: FlaskClient, auth: Auth, token_headers: TokenFactory,
) -> None:
    location = create_order(client, auth["customer"])
    assert_error(client.get(ORDERS), 401)
    assert_error(client.post(ORDERS, json={"items": [line()]}), 401)
    assert_error(client.get(location), 401)
    assert_error(update_status(client, location, "cancelled", {}), 401)
    assert_error(client.get(location, headers={"Authorization": "Bearer invalid"}), 401)
    assert_error(client.get(location, headers=token_headers(999, None)), 401)
    assert_error(client.get(location, headers=auth["other_customer"]), 403)
    assert_error(update_status(client, location, "cancelled", auth["other_customer"]), 403)

    forged_role = token_headers(2, {"role": "admin"})
    assert_error(client.get(location, headers=forged_role), 403)
    assert client.get(location, headers=auth["admin"]).status_code == 200

    missing = f"{ORDERS}/999"
    assert_error(client.get(missing, headers=auth["customer"]), 404)
    assert_error(update_status(client, missing, "cancelled", auth["admin"]), 404)


def test_staff_progresses_order_and_rejects_invalid_transitions(client: FlaskClient, auth: Auth) -> None:
    location = create_order(client, auth["customer"])
    assert_error(update_status(client, location, "ready", auth["admin"]), 409)
    assert_error(update_status(client, location, "preparing", auth["customer"]), 403)
    assert_error(update_status(client, location, "pending", auth["customer"]), 403)

    for status in ("preparing", "ready", "completed"):
        changed = update_status(client, location, status, auth["admin"])
        assert changed.status_code == 200
        assert changed.json["data"]["status"] == status
        repeated = update_status(client, location, status, auth["admin"])
        assert repeated.status_code == 200
        assert repeated.json == changed.json
        assert client.get(location, headers=auth["customer"]).json["data"]["status"] == status
        if status == "preparing":
            assert_error(update_status(client, location, "cancelled", auth["customer"]), 409)
        if status == "ready":
            assert_error(update_status(client, location, "cancelled", auth["admin"]), 409)

    assert_error(update_status(client, location, "cancelled", auth["admin"]), 409)
    assert_error(update_status(client, location, "pending", auth["admin"]), 409)


@pytest.mark.parametrize(
    ("role", "preparing"),
    [("customer", False), ("admin", False), ("admin", True)],
)
def test_cancellation_and_idempotent_retry(
    client: FlaskClient, auth: Auth, role: str, preparing: bool,
) -> None:
    location = create_order(client, auth["customer"])
    if preparing:
        assert update_status(client, location, "preparing", auth["admin"]).status_code == 200

    cancelled = update_status(client, location, "cancelled", auth[role])
    assert cancelled.status_code == 200
    assert cancelled.json["data"]["status"] == "cancelled"
    repeated = update_status(client, location, "cancelled", auth[role])
    assert repeated.status_code == 200
    assert repeated.json == cancelled.json
    assert_error(update_status(client, location, "preparing", auth["admin"]), 409)


@pytest.mark.parametrize("body", [{}, {"status": []}, {"status": "Pending"}, {"status": "ready", "user_id": 2}])
def test_invalid_status_payload(client: FlaskClient, auth: Auth, body: object) -> None:
    location = create_order(client, auth["customer"])
    response = client.patch(f"{location}/status", json=body, headers=auth["admin"])
    assert_error(response, 400)
    assert client.get(location, headers=auth["customer"]).json["data"]["status"] == "pending"


def test_inserting_customizations_failure_rolls_back_order(
    client: FlaskClient, auth: Auth, db: TestDatabase,
) -> None:
    create_order(client, auth["customer"])
    db.reject_topping_inserts()
    failed = client.post(
        ORDERS,
        json={"items": [line(), line(2, customization_ids=(1, 3, 4, 5))]},
        headers=auth["customer"],
    )
    assert_error(failed, 500)
    assert db.order_counts() == (1, 1, 3)
    response = client.get(ORDERS, headers=auth["customer"])
    assert response.status_code == 200
    assert len(response.json["data"]) == 1


@pytest.mark.parametrize("options", [None, [], [5]])
def test_checkout_supports_plain_drinks_and_partial_customization(
    client: FlaskClient, auth: Auth, options: list[int] | None,
) -> None:
    drink: dict[str, object] = {"menu_item_id": 1, "quantity": 2}
    if options is not None:
        drink["customization_ids"] = options
    response = client.post(ORDERS, json={"items": [drink]}, headers=auth["customer"])
    assert response.status_code == 201
    order = response.json["data"]
    assert order["total_price"] == ("11.40" if options else "10.70")
    assert [option["customization_id"] for option in order["items"][0]["customizations"]] == (options or [])


def test_deleted_customer_cannot_use_a_previously_issued_token(
    client: FlaskClient, auth: Auth, db: TestDatabase,
) -> None:
    headers = auth["other_customer"]
    assert client.get(ORDERS, headers=headers).status_code == 200
    db.execute("DELETE FROM users WHERE id = %s", (2,))
    assert_error(client.get(ORDERS, headers=headers), 401)
    assert_error(client.post(ORDERS, json={"items": [line()]}, headers=headers), 401)
    assert db.order_counts() == (0, 0, 0)
