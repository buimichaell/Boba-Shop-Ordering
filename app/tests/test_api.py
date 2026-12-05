from datetime import timedelta

from flask_jwt_extended import create_access_token
import pytest

from app import create_app
from app.errors import APIError
from conftest import validate_test_database


@pytest.mark.parametrize("method, path", [("post", "/api/v1/menu"), ("patch", "/api/v1/menu/1"),
    ("delete", "/api/v1/menu/1"), ("post", "/api/v1/orders"), ("get", "/api/v1/orders"),
    ("get", "/api/v1/orders/1"), ("patch", "/api/v1/orders/1/status")])
def test_protected_routes_reject_anonymous_requests(client, method, path):
    response = getattr(client, method)(path)
    assert response.status_code == 401
    assert set(response.json) == {"code", "message", "details"}


@pytest.mark.parametrize("identity", ["abc", "0", "2147483648"])
def test_invalid_identity_rejected_before_database_access(app, client, identity):
    with app.app_context():
        token = create_access_token(identity=identity)
    assert client.get("/api/v1/orders", headers={"Authorization": "Bearer " + token}).status_code == 401


def test_invalid_and_expired_tokens(app, client):
    assert client.get("/api/v1/orders", headers={"Authorization": "Bearer bad"}).status_code == 401
    with app.app_context():
        token = create_access_token(identity="1", expires_delta=timedelta(seconds=-1))
    assert client.get("/api/v1/orders", headers={"Authorization": "Bearer " + token}).status_code == 401


@pytest.mark.parametrize("path", ["/api/v1/menu?page=0", "/api/v1/menu?page=x", "/api/v1/menu?per_page=101",
    "/api/v1/menu?available=bad", "/api/v1/menu?q=", "/api/v1/menu/options?type=bad"])
def test_invalid_filters_before_database_access(client, path):
    response = client.get(path)
    assert response.status_code == 422
    assert set(response.json) == {"code", "message", "details"}


def test_json_404_and_405_preserve_http_semantics(client):
    response = client.get("/api/v1/missing")
    assert response.status_code == 404
    assert response.json["code"] == "NOT_FOUND"
    response = client.put("/api/v1/menu")
    assert response.status_code == 405
    assert "GET" in response.headers["Allow"]


def test_central_api_error_preserves_details(app):
    @app.get("/_pytest/api-error")
    def fail():
        raise APIError("EXAMPLE", "Validation failed.", 422, {"field": "quantity"})
    response = app.test_client().get("/_pytest/api-error")
    assert response.status_code == 422
    assert response.json == {"code": "EXAMPLE", "message": "Validation failed.", "details": {"field": "quantity"}}


def test_unexpected_error_does_not_expose_internal_message(app):
    app.config["PROPAGATE_EXCEPTIONS"] = False
    @app.get("/_pytest/internal-error")
    def fail():
        raise RuntimeError("internal-only-diagnostic")
    response = app.test_client().get("/_pytest/internal-error")
    assert response.status_code == 500
    assert response.json["code"] == "INTERNAL_SERVER_ERROR"
    assert "internal-only-diagnostic" not in response.get_data(as_text=True)


@pytest.mark.parametrize("name, development", [("boba_shop", "boba_shop"), ("boba_shop_test", "BOBA_SHOP_TEST"),
    ("boba;drop_test", "boba_shop"), ("", "boba_shop"), (None, "boba_shop")])
def test_database_guard_rejects_unsafe_or_shared_names(name, development):
    with pytest.raises(ValueError, match="_test"):
        validate_test_database(name, development)


def test_database_guard_accepts_dedicated_name():
    assert validate_test_database("boba_shop_test", "boba_shop") == "boba_shop_test"


def test_factory_rejects_development_database_in_test_configuration(monkeypatch):
    monkeypatch.setenv("DB_NAME", "boba_shop")
    with pytest.raises(ValueError, match="separate database"):
        create_app({"DB_NAME": "boba_shop"}, config_name="testing")


def test_factory_rejects_unknown_environment():
    with pytest.raises(ValueError, match="Invalid application environment"):
        create_app(config_name="nonexistent")


def test_existing_authentication_manager_and_callbacks_are_preserved():
    from flask import Flask
    from flask_jwt_extended import JWTManager
    from app.routes.menu import menu_bp
    from app.routes.orders import orders_bp
    app = Flask(__name__)
    app.config["JWT_SECRET_KEY"] = "existing-auth-manager-" * 3
    manager = JWTManager(app)
    manager.unauthorized_loader(lambda reason: ({"existing_callback": True}, 401))
    app.register_blueprint(menu_bp)
    app.register_blueprint(orders_bp)
    assert app.extensions["flask-jwt-extended"] is manager
    assert app.test_client().get("/api/v1/orders").json == {"existing_callback": True}
