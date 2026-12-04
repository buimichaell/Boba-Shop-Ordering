from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
import os

import click
from flask import Blueprint, abort, current_app, g, jsonify, request, url_for
from flask_jwt_extended import JWTManager, get_jwt_identity, verify_jwt_in_request
import mysql.connector
from werkzeug.exceptions import HTTPException

from app.db import get_db

menu_bp = Blueprint("menu", __name__, url_prefix="/api/v1/menu")


def _error_response(status, message, code=None):
    return jsonify(error={"code": code or str(status), "message": message}), status


def _http_error(error):
    response = error.get_response()
    response.set_data(current_app.json.dumps({"error": {
        "code": error.name.lower().replace(" ", "_"), "message": error.description,
    }}))
    response.content_type = "application/json"
    return response


def _database_error(error):
    current_app.logger.error("Menu/order database operation failed (errno=%s)", error.errno)
    if isinstance(error, (mysql.connector.InterfaceError, mysql.connector.OperationalError)):
        return _error_response(503, "The database is unavailable.", "database_unavailable")
    return _error_response(500, "The database operation failed.", "database_error")


menu_bp.register_error_handler(HTTPException, _http_error)
menu_bp.register_error_handler(mysql.connector.Error, _database_error)


@menu_bp.record_once
def _configure_jwt(state):
    app = state.app
    if not app.config.get("JWT_SECRET_KEY") and os.getenv("JWT_SECRET_KEY"):
        app.config["JWT_SECRET_KEY"] = os.environ["JWT_SECRET_KEY"]
    if "flask-jwt-extended" not in app.extensions:
        manager = JWTManager(app)
        manager.unauthorized_loader(lambda reason: _error_response(401, "A Bearer token is required.", "unauthorized"))
        manager.invalid_token_loader(lambda reason: _error_response(401, "The access token is invalid.", "unauthorized"))
        manager.expired_token_loader(lambda header, payload: _error_response(401, "The access token has expired.", "unauthorized"))


def _authenticated(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if (request.headers.get("Authorization")
                and current_app.config.get("JWT_ALGORITHM", "HS256").startswith("HS")
                and not (current_app.config.get("JWT_SECRET_KEY") or current_app.config.get("SECRET_KEY"))):
            abort(503, description="Configure JWT_SECRET_KEY before using authenticated routes.")
        verify_jwt_in_request()
        identity = get_jwt_identity()
        if (not isinstance(identity, str) or not identity.isascii() or not identity.isdecimal()
                or len(identity) > 10 or not 0 < int(identity) <= 2147483647):
            abort(401, description="The token must identify a user.")
        with get_db().cursor(dictionary=True) as cursor:
            cursor.execute("SELECT id, role FROM users WHERE id = %s", (int(identity),))
            g.current_user = cursor.fetchone()
        if g.current_user is None:
            abort(401, description="The account no longer exists.")
        return view(*args, **kwargs)
    return wrapped


def _admin_required(view):
    @wraps(view)
    @_authenticated
    def wrapped(*args, **kwargs):
        if g.current_user["role"] != "admin":
            abort(403, description="Administrator access is required.")
        return view(*args, **kwargs)
    return wrapped


@contextmanager
def _transaction():
    db = get_db()
    if not db.in_transaction:
        db.start_transaction()
    try:
        with db.cursor(dictionary=True) as cursor:
            yield cursor
        db.commit()
    except Exception:
        db.rollback()
        raise


def _json_body(allowed, required=()):
    body = request.get_json()
    if not isinstance(body, dict):
        abort(400, description="The JSON body must be an object.")
    _fields(body, allowed, required)
    return body


def _fields(body, allowed, required=()):
    if set(body) - set(allowed):
        abort(400, description="The request contains unsupported fields.")
    if set(required) - set(body):
        abort(400, description="Required fields: " + ", ".join(sorted(required)))


def _integer(value, name, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        abort(400, description=f"{name} must be an integer between 1 and {maximum}.")
    return value


def _pagination():
    result = []
    for key, default, maximum in (("page", "1", 1000000), ("per_page", "20", 100)):
        value = request.args.get(key, default)
        if not value.isascii() or not value.isdecimal() or len(value) > 7:
            abort(400, description=f"{key} must be a positive integer.")
        result.append(_integer(int(value), key, maximum))
    return tuple(result)


def _serialize(value):
    if isinstance(value, Decimal):
        return format(value, ".2f")
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: bool(item) if key == "is_available" else _serialize(item)
                for key, item in value.items()}
    return value


def _page_response(rows, total, page, per_page):
    return jsonify(data=_serialize(rows), pagination={
        "page": page, "per_page": per_page, "total": total,
        "total_pages": (total + per_page - 1) // per_page,
    })


def _menu_values(body, creating=False):
    _fields(body, {"name", "description", "price", "is_available"}, {"name", "price"} if creating else ())
    if not body:
        abort(400, description="At least one field is required.")
    values = dict(body)
    if "name" in values:
        name = values["name"]
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 100:
            abort(400, description="name must contain 1-100 characters.")
        values["name"] = name.strip()
    if "description" in values:
        description = values["description"]
        if description is not None and (not isinstance(description, str) or len(description) > 255):
            abort(400, description="description must be text of at most 255 characters, or null.")
    if "is_available" in values and type(values["is_available"]) is not bool:
        abort(400, description="is_available must be a boolean.")
    if "price" in values:
        try:
            raw = values["price"]
            if isinstance(raw, bool) or not isinstance(raw, (str, int, float, Decimal)):
                raise ValueError
            price = Decimal(str(raw))
            if not price.is_finite() or not 0 <= price <= Decimal("9999.99") or price != price.quantize(Decimal("0.01")):
                raise ValueError
            values["price"] = price.quantize(Decimal("0.01"))
        except (ValueError, InvalidOperation):
            abort(400, description="price must be 0-9999.99 with at most two decimal places.")
    return values


def _menu_item(item_id):
    _integer(item_id, "id", 2147483647)
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT * FROM menu_items WHERE id = %s", (item_id,))
        item = cursor.fetchone()
    if item is None:
        abort(404, description="The menu item was not found.")
    return item


@menu_bp.get("")
def list_menu():
    page, per_page = _pagination()
    available = request.args.get("available", "true")
    if available not in {"true", "false", "all"}:
        abort(400, description="available must be true, false, or all.")
    clauses, params = [], []
    if available != "all":
        clauses.append("is_available = %s")
        params.append(available == "true")
    if "q" in request.args:
        query = request.args["q"].strip()
        if not query or len(query) > 100:
            abort(400, description="q must contain 1-100 characters.")
        clauses.append("name LIKE %s")
        params.append("%" + query + "%")
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT COUNT(*) AS total FROM menu_items" + where, tuple(params))
        total = cursor.fetchone()["total"]
        cursor.execute("SELECT * FROM menu_items" + where + " ORDER BY id LIMIT %s OFFSET %s",
                       tuple(params + [per_page, (page - 1) * per_page]))
        return _page_response(cursor.fetchall(), total, page, per_page)


@menu_bp.get("/options")
def list_options():
    page, per_page = _pagination()
    kind = request.args.get("type")
    if kind is not None and kind not in {"size", "sweetness", "ice", "topping"}:
        abort(400, description="type must be size, sweetness, ice, or topping.")
    where = " WHERE is_available = TRUE" + (" AND type = %s" if kind else "")
    params = (kind,) if kind else ()
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT COUNT(*) AS total FROM customizations" + where, params)
        total = cursor.fetchone()["total"]
        cursor.execute("SELECT * FROM customizations" + where + " ORDER BY id LIMIT %s OFFSET %s",
                       params + (per_page, (page - 1) * per_page))
        return _page_response(cursor.fetchall(), total, page, per_page)


@menu_bp.get("/<int:item_id>")
def get_menu_item(item_id):
    return jsonify(data=_serialize(_menu_item(item_id)))


@menu_bp.post("")
@_admin_required
def create_menu_item():
    values = _menu_values(_json_body({"name", "description", "price", "is_available"}), creating=True)
    try:
        with _transaction() as cursor:
            columns = ", ".join(values)
            placeholders = ", ".join(["%s"] * len(values))
            cursor.execute(f"INSERT INTO menu_items ({columns}) VALUES ({placeholders})", tuple(values.values()))
            item_id = cursor.lastrowid
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            abort(409, description="A drink with that name already exists.")
        raise
    return jsonify(data=_serialize(_menu_item(item_id))), 201, {"Location": url_for("menu.get_menu_item", item_id=item_id)}


@menu_bp.patch("/<int:item_id>")
@_admin_required
def update_menu_item(item_id):
    values = _menu_values(_json_body({"name", "description", "price", "is_available"}))
    _menu_item(item_id)
    try:
        with _transaction() as cursor:
            assignments = ", ".join(f"{key} = %s" for key in values)
            cursor.execute(f"UPDATE menu_items SET {assignments} WHERE id = %s", tuple(values.values()) + (item_id,))
    except mysql.connector.IntegrityError as error:
        if error.errno == 1062:
            abort(409, description="A drink with that name already exists.")
        raise
    return jsonify(data=_serialize(_menu_item(item_id)))


@menu_bp.delete("/<int:item_id>")
@_admin_required
def delete_menu_item(item_id):
    _menu_item(item_id)
    with _transaction() as cursor:
        cursor.execute("UPDATE menu_items SET is_available = FALSE WHERE id = %s", (item_id,))
    return "", 204


@menu_bp.cli.command("seed-molly")
def seed_molly():
    """Add Molly Tea-inspired demo drinks without editing the shared seed file."""
    # Names inspired by https://usa.mollytea.com/product-categories/.
    # Prices in USD and customization rules are student-project examples.
    drinks = [
        ("Premium Jasmine Milk Tea", "Fresh milk with floral jasmine tea.", "5.75"),
        ("Gardenia Milk Tea", "Fresh milk with fragrant gardenia tea.", "5.75"),
        ("White Champaca Milk Tea", "A mellow floral tea blended with fresh milk.", "6.00"),
        ("Osmanthus Milk Tea", "Milk tea featuring a light osmanthus aroma.", "5.75"),
        ("Snowy Jasmine", "Jasmine milk tea with floral cream and pecan pieces.", "6.75"),
        ("Snowy Gardenia", "Gardenia milk tea with floral cream and pecan pieces.", "6.75"),
    ]
    with _transaction() as cursor:
        cursor.executemany(
            "INSERT INTO menu_items (name, description, price) VALUES (%s, %s, %s) "
            "ON DUPLICATE KEY UPDATE name = menu_items.name", drinks,
        )
    click.echo("Molly Tea-inspired sample drinks added. Existing menu records preserved.")
