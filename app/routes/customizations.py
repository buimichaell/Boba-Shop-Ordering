from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from flask import Blueprint, Response, abort, jsonify, request
from mysql.connector import Error, IntegrityError, errorcode
from mysql.connector.cursor import MySQLCursorDict
from werkzeug.exceptions import HTTPException

from app.db import get_db
from app.routes.menu import (
    _admin_required,
    _database_error,
    _error_response,
    _http_error,
    _integer,
    _json_body,
    _page_response,
    _pagination,
    _serialize,
    _transaction,
)


customizations_bp = Blueprint("customizations", __name__, url_prefix="/api/v1/customizations")
customizations_bp.register_error_handler(HTTPException, _http_error)
customizations_bp.register_error_handler(Error, _database_error)

CUSTOMIZATION_COLUMNS = "id, name, type, extra_price, is_available"
CUSTOMIZATION_FIELDS = {"name", "type", "extra_price", "is_available"}
CUSTOMIZATION_TYPES = {"size", "sweetness", "ice", "topping"}


@customizations_bp.errorhandler(IntegrityError)
def _integrity_error(error: IntegrityError) -> tuple[Response, int]:
    if error.errno == errorcode.ER_DUP_ENTRY:
        return _error_response(409, "A customization with that name and type already exists.", "conflict")
    return _database_error(error)


def _extra_price(raw: object) -> Decimal:
    message = "extra_price must be 0-9999.99 with at most two decimal places."
    if isinstance(raw, bool) or not isinstance(raw, (str, int, float, Decimal)):
        abort(400, description=message)
    try:
        price = Decimal(str(raw))
        if price.is_finite() and 0 <= price <= Decimal("9999.99"):
            rounded = price.quantize(Decimal("0.01"))
            if price == rounded:
                return rounded
    except InvalidOperation:
        pass
    abort(400, description=message)


def _customization_values(*, creating: bool = False) -> dict[str, Any]:
    values = _json_body(CUSTOMIZATION_FIELDS, {"name", "type"} if creating else ())
    if not values:
        abort(400, description="At least one field is required.")
    if "name" in values:
        name = values["name"]
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
            abort(400, description="name must contain 1-100 characters.")
        values["name"] = name.strip()
    if "type" in values:
        kind = values["type"]
        if not isinstance(kind, str) or kind not in CUSTOMIZATION_TYPES:
            abort(400, description="type must be size, sweetness, ice, or topping.")
    if "extra_price" in values:
        values["extra_price"] = _extra_price(values["extra_price"])
    if "is_available" in values and type(values["is_available"]) is not bool:
        abort(400, description="is_available must be a boolean.")
    return values


def _fetch_customization(cursor: MySQLCursorDict, customization_id: int) -> dict[str, Any]:
    cursor.execute(
        f"SELECT {CUSTOMIZATION_COLUMNS} FROM customizations WHERE id = %s FOR UPDATE",
        (customization_id,),
    )
    customization = cursor.fetchone()
    if customization is None:
        abort(404, description="The customization was not found.")
    return customization


@customizations_bp.get("")
@_admin_required
def list_customizations() -> Response:
    page, per_page = _pagination()
    kind = request.args.get("type")
    if kind is not None and kind not in CUSTOMIZATION_TYPES:
        abort(400, description="type must be size, sweetness, ice, or topping.")
    available = request.args.get("available", "all")
    if available not in {"true", "false", "all"}:
        abort(400, description="available must be true, false, or all.")

    clauses, parameters = [], []
    if kind is not None:
        clauses.append("type = %s")
        parameters.append(kind)
    if available != "all":
        clauses.append("is_available = %s")
        parameters.append(available == "true")
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT COUNT(*) AS total FROM customizations" + where, tuple(parameters))
        total = cursor.fetchone()["total"]
        cursor.execute(
            f"SELECT {CUSTOMIZATION_COLUMNS} FROM customizations{where} ORDER BY id LIMIT %s OFFSET %s",
            (*parameters, per_page, (page - 1) * per_page),
        )
        return _page_response(cursor.fetchall(), total, page, per_page)


@customizations_bp.post("")
@_admin_required
def create_customization() -> tuple[Response, int]:
    values = _customization_values(creating=True)
    columns = ", ".join(values)
    placeholders = ", ".join(["%s"] * len(values))
    with _transaction() as cursor:
        cursor.execute(
            f"INSERT INTO customizations ({columns}) VALUES ({placeholders})",
            tuple(values.values()),
        )
        customization = _fetch_customization(cursor, cursor.lastrowid)
    return jsonify(data=_serialize(customization)), 201


@customizations_bp.patch("/<int:customization_id>")
@_admin_required
def update_customization(customization_id: int) -> Response:
    _integer(customization_id, "id", 2_147_483_647)
    values = _customization_values()
    assignments = ", ".join(f"{field} = %s" for field in values)
    with _transaction() as cursor:
        cursor.execute(
            f"UPDATE customizations SET {assignments} WHERE id = %s",
            (*values.values(), customization_id),
        )
        customization = _fetch_customization(cursor, customization_id)
    return jsonify(data=_serialize(customization))


@customizations_bp.delete("/<int:customization_id>")
@_admin_required
def delete_customization(customization_id: int) -> tuple[str, int]:
    _integer(customization_id, "id", 2_147_483_647)
    with _transaction() as cursor:
        cursor.execute(
            "UPDATE customizations SET is_available = FALSE WHERE id = %s",
            (customization_id,),
        )
        _fetch_customization(cursor, customization_id)
    return "", 204
