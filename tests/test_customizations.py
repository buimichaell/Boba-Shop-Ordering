from __future__ import annotations

from flask.testing import FlaskClient
import pytest


CUSTOMIZATIONS = "/api/v1/customizations"
OPTIONS = "/api/v1/menu/options"
ORDERS = "/api/v1/orders"
Auth = dict[str, dict[str, str]]


def test_staff_lists_active_and_inactive_options(client: FlaskClient, auth: Auth) -> None:
    staff = auth["admin"]
    response = client.get(f"{CUSTOMIZATIONS}?type=topping&per_page=2", headers=staff)
    assert response.status_code == 200
    assert response.json["pagination"] == {"page": 1, "per_page": 2, "total": 7, "total_pages": 4}
    assert [(row["name"], row["is_available"]) for row in response.json["data"]] == [
        ("Boba", True),
        ("Grass Jelly", False),
    ]

    inactive = client.get(f"{CUSTOMIZATIONS}?available=false", headers=staff)
    assert inactive.status_code == 200
    assert [row["name"] for row in inactive.json["data"]] == ["Grass Jelly"]
    assert client.get(f"{CUSTOMIZATIONS}?available=maybe", headers=staff).status_code == 400
    assert client.get(f"{CUSTOMIZATIONS}?type=flavor", headers=staff).status_code == 400


def test_staff_manages_customizations(client: FlaskClient, auth: Auth) -> None:
    staff = auth["admin"]
    created = client.post(CUSTOMIZATIONS, json={"name": "  Honey  ", "type": "topping"}, headers=staff)
    assert created.status_code == 201
    option = created.json["data"]
    option_url = f"{CUSTOMIZATIONS}/{option['id']}"
    assert option == {
        "id": option["id"],
        "name": "Honey",
        "type": "topping",
        "extra_price": "0.00",
        "is_available": True,
    }
    listing = client.get(f"{OPTIONS}?type=topping")
    assert listing.status_code == 200
    assert option in listing.json["data"]

    updated = client.patch(
        option_url,
        json={"name": "Honey Syrup", "type": "sweetness", "extra_price": "0.45"},
        headers=staff,
    )
    assert updated.status_code == 200
    assert updated.json["data"] == {
        **option,
        "name": "Honey Syrup",
        "type": "sweetness",
        "extra_price": "0.45",
    }
    assert updated.json["data"] in client.get(f"{OPTIONS}?type=sweetness").json["data"]

    assert client.delete(option_url, headers=staff).status_code == 204
    assert client.delete(option_url, headers=staff).status_code == 204
    public = client.get(f"{OPTIONS}?type=sweetness").json["data"]
    assert option["id"] not in {row["id"] for row in public}
    reenabled = client.patch(option_url, json={"is_available": True}, headers=staff)
    assert reenabled.status_code == 200
    assert reenabled.json["data"] == updated.json["data"]


def test_only_staff_can_manage_customizations(client: FlaskClient, auth: Auth) -> None:
    cases = [
        ("GET", CUSTOMIZATIONS, None),
        ("POST", CUSTOMIZATIONS, {"name": "Honey", "type": "topping"}),
        ("PATCH", f"{CUSTOMIZATIONS}/5", {"extra_price": "1.00"}),
        ("DELETE", f"{CUSTOMIZATIONS}/5", None),
    ]
    for method, path, body in cases:
        assert client.open(path, method=method, json=body).status_code == 401
        assert client.open(path, method=method, json=body, headers=auth["customer"]).status_code == 403

    assert any(row["name"] == "Boba" for row in client.get(OPTIONS).json["data"])


@pytest.mark.parametrize(
    ("method", "body"),
    [
        ("POST", {"name": "Honey"}),
        ("POST", {"name": " ", "type": "topping"}),
        ("POST", {"name": "Honey", "type": "flavor"}),
        ("POST", {"name": "Honey", "type": ["topping"]}),
        ("PATCH", {}),
        ("PATCH", {"extra_price": "-0.01"}),
        ("PATCH", {"extra_price": "0.001"}),
        ("PATCH", {"extra_price": "10000"}),
        ("PATCH", {"extra_price": "NaN"}),
        ("PATCH", {"extra_price": True}),
        ("PATCH", {"is_available": 0}),
        ("PATCH", {"price": "0.40"}),
    ],
)
def test_rejects_invalid_customization_values(
    client: FlaskClient, auth: Auth, method: str, body: dict[str, object],
) -> None:
    path = CUSTOMIZATIONS if method == "POST" else f"{CUSTOMIZATIONS}/5"
    response = client.open(path, method=method, json=body, headers=auth["admin"])
    assert response.status_code == 400
    assert response.json["error"]["message"]


def test_duplicate_or_missing_customization(client: FlaskClient, auth: Auth) -> None:
    staff = auth["admin"]
    created = client.post(CUSTOMIZATIONS, json={"name": "Boba", "type": "topping"}, headers=staff)
    assert created.status_code == 409
    patched = client.patch(f"{CUSTOMIZATIONS}/7", json={"name": "Boba"}, headers=staff)
    assert patched.status_code == 409
    assert any(row["name"] == "Coconut Jelly" for row in client.get(OPTIONS).json["data"])

    unknown = f"{CUSTOMIZATIONS}/999"
    assert client.patch(unknown, json={"is_available": False}, headers=staff).status_code == 404
    assert client.delete(unknown, headers=staff).status_code == 404


def test_deactivated_customization_preserves_order_snapshot(client: FlaskClient, auth: Auth) -> None:
    customer = auth["customer"]
    order = {"items": [{"menu_item_id": 1, "quantity": 1, "customization_ids": [1, 3, 4, 5]}]}
    first = client.post(ORDERS, json=order, headers=customer)
    assert first.status_code == 201
    assert first.json["data"]["total_price"] == "5.70"

    option_url = f"{CUSTOMIZATIONS}/5"
    updated = client.patch(option_url, json={"extra_price": "1.25"}, headers=auth["admin"])
    assert updated.status_code == 200
    assert updated.json["data"]["extra_price"] == "1.25"
    assert client.delete(option_url, headers=auth["admin"]).status_code == 204

    saved = client.get(first.headers["Location"], headers=customer)
    assert saved.status_code == 200
    assert saved.json["data"] == first.json["data"]
    assert client.post(ORDERS, json=order, headers=customer).status_code == 409
