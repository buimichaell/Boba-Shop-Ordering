from __future__ import annotations

from flask.testing import FlaskClient


def test_health(client: FlaskClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json == {"status": "ok"}


def test_database_check_returns_seeded_drinks(client: FlaskClient) -> None:
    response = client.get("/api/v1/db-test")
    assert response.status_code == 200
    assert {row["id"] for row in response.json["data"]} == {1, 2, 3}


def test_menu_listing_and_options(client: FlaskClient) -> None:
    response = client.get("/api/v1/menu?per_page=1")
    assert response.status_code == 200
    assert response.json["pagination"] == {"page": 1, "per_page": 1, "total": 2, "total_pages": 2}
    assert [row["name"] for row in response.json["data"]] == ["Jasmine Milk Tea"]

    response = client.get("/api/v1/menu?available=all&q=Taro")
    assert response.status_code == 200
    assert len(response.json["data"]) == 1
    assert response.json["data"][0]["is_available"] is False

    response = client.get("/api/v1/menu/1")
    assert response.status_code == 200
    assert response.json["data"]["price"] == "5.35"

    response = client.get("/api/v1/menu/options?type=topping")
    assert response.status_code == 200
    toppings = response.json["data"]
    assert len(toppings) == 6
    assert all(row["type"] == "topping" and row["is_available"] is True for row in toppings)
    assert toppings[0]["name"] == "Boba"
    assert toppings[0]["extra_price"] == "0.35"


def test_menu_staff_management(client: FlaskClient, auth: dict[str, dict[str, str]]) -> None:
    drink = {"name": "Osmanthus Milk Tea", "price": "4.70"}
    assert client.post("/api/v1/menu", json=drink).status_code == 401
    assert client.post("/api/v1/menu", json=drink, headers=auth["customer"]).status_code == 403

    created = client.post("/api/v1/menu", json=drink, headers=auth["admin"])
    assert created.status_code == 201
    location = created.headers["Location"]
    assert client.get(location).json["data"]["price"] == "4.70"

    updated = client.patch(location, json={"price": "5.00"}, headers=auth["admin"])
    assert updated.status_code == 200
    assert updated.json["data"]["price"] == "5.00"
    assert client.delete(location, headers=auth["admin"]).status_code == 204
    assert client.get(location).json["data"]["is_available"] is False
    assert client.get("/api/v1/menu?q=Osmanthus").json["data"] == []
