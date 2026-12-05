from __future__ import annotations

from datetime import timedelta

from flask import Flask
from flask.testing import FlaskClient
from flask_jwt_extended import create_access_token
from mysql.connector import IntegrityError
import pytest


@pytest.mark.parametrize("path", [
    "/api/v1/menu?page=0",
    "/api/v1/menu?page=abc",
    "/api/v1/menu?per_page=101",
    "/api/v1/menu?available=bad",
    "/api/v1/menu?q=",
    "/api/v1/menu/options?type=bad",
])
def test_invalid_menu_filters(client: FlaskClient, path: str) -> None:
    response = client.get(path)
    assert response.status_code == 400
    assert set(response.json["error"]) == {"code", "message"}


@pytest.mark.parametrize("payload", [
    {}, {"name": "Tea"}, {"name": " ", "price": 1}, {"name": "Tea", "price": -1},
    {"name": "Tea", "price": "NaN"}, {"name": "Tea", "price": True},
    {"name": "Tea", "price": "1.001"}, {"name": "Tea", "price": 1, "is_available": "false"},
    {"name": "Tea", "price": 1, "id": 99},
])
def test_invalid_menu_mutation(
    client: FlaskClient, auth: dict[str, dict[str, str]], payload: dict[str, object],
) -> None:
    response = client.post("/api/v1/menu", headers=auth["admin"], json=payload)
    assert response.status_code == 400
    assert set(response.json["error"]) == {"code", "message"}


def test_menu_name_conflict_and_missing_item(
    client: FlaskClient, auth: dict[str, dict[str, str]],
) -> None:
    response = client.post(
        "/api/v1/menu", headers=auth["admin"], json={"name": "Jasmine Milk Tea", "price": 5}
    )
    assert response.status_code == 409
    assert client.get("/api/v1/menu/2147483647").status_code == 404


@pytest.mark.parametrize("identity, expired", [
    ("abc", False), ("0", False), ("2147483648", False), ("1", True),
])
def test_invalid_token_subjects_and_expiration(
    app: Flask, client: FlaskClient, identity: str, expired: bool,
) -> None:
    with app.app_context():
        expiration = timedelta(seconds=-1) if expired else timedelta(minutes=5)
        token = create_access_token(identity=identity, expires_delta=expiration)
    response = client.get("/api/v1/orders", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert set(response.json["error"]) == {"code", "message"}


def test_malformed_json_and_unsupported_method(
    client: FlaskClient, auth: dict[str, dict[str, str]],
) -> None:
    malformed = client.post(
        "/api/v1/menu", data="{", content_type="application/json", headers=auth["admin"]
    )
    assert malformed.status_code == 400
    assert set(malformed.json["error"]) == {"code", "message"}
    assert client.post("/api/v1/menu", data="plain", headers=auth["admin"]).status_code == 415
    unsupported = client.put("/api/v1/orders")
    assert unsupported.status_code == 405
    assert "GET" in unsupported.headers["Allow"]


def test_database_rejects_orphan_order_item(app: Flask) -> None:
    from app.db import get_db

    with app.app_context(), get_db().cursor(dictionary=True) as cursor:
        with pytest.raises(IntegrityError):
            cursor.execute(
                "INSERT INTO order_items (order_id, menu_item_id, quantity, unit_price) "
                "VALUES (%s, %s, %s, %s)",
                (2147483647, 1, 1, "5.00"),
            )
