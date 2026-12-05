from __future__ import annotations

from flask import Flask
from flask.testing import FlaskClient
from flask_jwt_extended import decode_token
import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from conftest import TestDatabase


REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
NEW_ACCOUNT = {
    "name": "Casey",
    "email": "casey@example.test",
    "password": "a longer password",
}


def test_customer_registration_login_and_order(client: FlaskClient, app: Flask) -> None:
    from app.db import get_db

    registered = client.post(REGISTER, json={
        **NEW_ACCOUNT, "name": "  Casey  ", "email": "  CASEY@Example.TEST  ",
    })
    assert registered.status_code == 201
    account = registered.json["data"]
    assert account == {
        "id": account["id"], "name": "Casey", "email": NEW_ACCOUNT["email"], "role": "customer",
    }
    with app.app_context(), get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT password_hash FROM users WHERE id = %s", (account["id"],))
        stored_hash = cursor.fetchone()["password_hash"]
        assert stored_hash != NEW_ACCOUNT["password"]
        assert check_password_hash(stored_hash, NEW_ACCOUNT["password"])

    signed_in = client.post(LOGIN, json={
        "email": " Casey@Example.Test ", "password": NEW_ACCOUNT["password"],
    })
    assert signed_in.status_code == 200
    assert signed_in.headers["Cache-Control"] == "no-store"
    assert signed_in.json["data"]["user"] == account
    access_token = signed_in.json["data"]["access_token"]
    with app.app_context():
        assert decode_token(access_token)["sub"] == str(account["id"])

    headers = {"Authorization": f"Bearer {access_token}"}
    order = client.post("/api/v1/orders", headers=headers, json={
        "items": [{"menu_item_id": 1, "quantity": 1, "customization_ids": [1, 3, 4]}],
    })
    assert order.status_code == 201
    assert order.json["data"]["user_id"] == account["id"]
    assert client.post("/api/v1/menu", headers=headers, json={"name": "New", "price": 4}).status_code == 403


def test_duplicate_registration_and_bad_credentials(client: FlaskClient) -> None:
    assert client.post(REGISTER, json=NEW_ACCOUNT).status_code == 201
    duplicate = client.post(REGISTER, json={**NEW_ACCOUNT, "email": " CASEY@example.test "})
    assert duplicate.status_code == 409
    known = client.post(LOGIN, json={"email": NEW_ACCOUNT["email"], "password": "wrong password"})
    unknown = client.post(LOGIN, json={"email": "absent@example.test", "password": "wrong password"})
    assert known.status_code == unknown.status_code == 401
    assert known.json == unknown.json
    assert set(known.json["error"]) == {"code", "message"}


@pytest.mark.parametrize("invalid", [
    {"name": ""},
    {"email": "two..dots@example.test"},
    {"email": "not-an-address"},
    {"password": "short"},
    {"password": None},
    {"role": "admin"},
])
def test_invalid_registration(client: FlaskClient, invalid: dict[str, object]) -> None:
    response = client.post(REGISTER, json={**NEW_ACCOUNT, **invalid})
    assert response.status_code == 400
    assert set(response.json["error"]) == {"code", "message"}


def test_provisioned_staff_can_sign_in(client: FlaskClient, db: TestDatabase) -> None:
    password = "admin fixture password"
    db.execute(
        "UPDATE users SET password_hash = %s WHERE email = %s",
        (generate_password_hash(password), "riley@example.test"),
    )
    signed_in = client.post(LOGIN, json={"email": "riley@example.test", "password": password})
    assert signed_in.status_code == 200
    assert signed_in.json["data"]["user"]["role"] == "admin"
    headers = {"Authorization": "Bearer " + signed_in.json["data"]["access_token"]}
    created = client.post("/api/v1/menu", headers=headers, json={"name": "New Drink", "price": 4})
    assert created.status_code == 201


def test_missing_signing_key_returns_service_error(client: FlaskClient, app: Flask) -> None:
    app.config.update(JWT_SECRET_KEY=None, SECRET_KEY=None, JWT_ALGORITHM="HS256")
    response = client.post(LOGIN, json={"email": NEW_ACCOUNT["email"], "password": NEW_ACCOUNT["password"]})
    assert response.status_code == 503
    assert set(response.json["error"]) == {"code", "message"}
