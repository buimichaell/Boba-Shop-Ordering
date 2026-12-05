from __future__ import annotations

from collections import Counter
from decimal import Decimal
from typing import Any, NamedTuple

from flask import Blueprint, Response, abort, g, jsonify, request, url_for
from mysql.connector import Error
from mysql.connector.cursor import MySQLCursorDict
from werkzeug.exceptions import HTTPException

from app.db import get_db
from app.routes.menu import (
    _authenticated,
    _database_error,
    _fields,
    _http_error,
    _integer,
    _json_body,
    _page_response,
    _pagination,
    _serialize,
    _transaction,
)

orders_bp = Blueprint("orders", __name__, url_prefix="/api/v1/orders")
orders_bp.register_error_handler(HTTPException, _http_error)
orders_bp.register_error_handler(Error, _database_error)

MAX_ID = 2_147_483_647
ZERO = Decimal("0.00")
ORDER_STATUSES = {"pending", "preparing", "ready", "completed", "cancelled"}
ADMIN_TRANSITIONS = {
    "pending": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"completed"},
}
ORDER_COLUMNS = "id, user_id, status, total_price, created_at"


class OrderLine(NamedTuple):
    menu_item_id: int
    quantity: int
    customization_ids: list[int]


def _order_lines() -> list[OrderLine]:
    body = _json_body({"items"}, {"items"})
    items = body["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        abort(400, description="items must contain 1-20 order lines.")

    lines = []
    required = {"menu_item_id", "quantity"}
    fields = required | {"customization_ids"}
    for item in items:
        if not isinstance(item, dict):
            abort(400, description="Each order line must be an object.")
        _fields(item, fields, required)
        menu_item_id = _integer(item["menu_item_id"], "menu_item_id", MAX_ID)
        quantity = _integer(item["quantity"], "quantity", 20)
        ids = item.get("customization_ids", [])
        if not isinstance(ids, list) or len(ids) > 8:
            abort(400, description="customization_ids must be a list of up to eight IDs.")
        customization_ids = [_integer(option_id, "customization_id", MAX_ID) for option_id in ids]
        if len(set(customization_ids)) != len(customization_ids):
            abort(400, description="Customization IDs must be distinct within each line.")
        lines.append(OrderLine(menu_item_id, quantity, customization_ids))
    return lines


def _catalog_rows(
    cursor: MySQLCursorDict, select: str, ids: set[int]
) -> dict[int, dict[str, Any]]:
    placeholders = ", ".join(["%s"] * len(ids))
    # Shared locks keep prices and availability stable until the order commits.
    cursor.execute(
        f"{select} WHERE id IN ({placeholders}) ORDER BY id FOR SHARE",
        tuple(sorted(ids)),
    )
    return {row["id"]: row for row in cursor.fetchall()}


def _fetch_order(
    cursor: MySQLCursorDict, order_id: int, *, for_update: bool = False
) -> dict[str, Any]:
    if not 1 <= order_id <= MAX_ID:
        abort(404, description="The order was not found.")
    lock = " FOR UPDATE" if for_update else ""
    cursor.execute(f"SELECT {ORDER_COLUMNS} FROM orders WHERE id = %s{lock}", (order_id,))
    order = cursor.fetchone()
    if order is None:
        abort(404, description="The order was not found.")
    if g.current_user["role"] != "admin" and order["user_id"] != g.current_user["id"]:
        abort(403, description="This order belongs to another account.")
    return order


def _order_detail(
    cursor: MySQLCursorDict, order: dict[str, Any], *, current: bool = False
) -> dict[str, Any]:
    params = (order["id"],)
    # Authentication may have already opened a repeatable-read snapshot.
    read_lock = " FOR SHARE" if current else ""
    cursor.execute(
        """
        SELECT oi.id, oi.menu_item_id, m.name AS menu_item_name, oi.quantity, oi.unit_price
        FROM order_items AS oi
        JOIN menu_items AS m ON m.id = oi.menu_item_id
        WHERE oi.order_id = %s
        ORDER BY oi.id
        """ + read_lock,
        params,
    )
    items = cursor.fetchall()
    cursor.execute(
        """
        SELECT oic.order_item_id, oic.customization_id, c.name, c.type, oic.price_at_order
        FROM order_item_customizations AS oic
        JOIN order_items AS oi ON oi.id = oic.order_item_id
        JOIN customizations AS c ON c.id = oic.customization_id
        WHERE oi.order_id = %s
        ORDER BY oic.id
        """ + read_lock,
        params,
    )
    options_by_item: dict[int, list[dict[str, Any]]] = {}
    for option in cursor.fetchall():
        item_id = option.pop("order_item_id")
        options_by_item.setdefault(item_id, []).append(option)
    for item in items:
        options = options_by_item.get(item["id"], [])
        item["customizations"] = options
        extras = sum((option["price_at_order"] for option in options), ZERO)
        item["line_total"] = item["quantity"] * (item["unit_price"] + extras)
    return {**order, "items": items}


@orders_bp.get("")
@_authenticated
def list_orders() -> Response:
    page, per_page = _pagination()
    status = request.args.get("status")
    if status is not None and status not in ORDER_STATUSES:
        abort(400, description="status must be a valid order status.")

    clauses = []
    params: list[int | str] = []
    if g.current_user["role"] != "admin":
        clauses.append("user_id = %s")
        params.append(g.current_user["id"])
    if status is not None:
        clauses.append("status = %s")
        params.append(status)

    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT COUNT(*) AS total FROM orders" + where, tuple(params))
        total = cursor.fetchone()["total"]
        cursor.execute(
            f"SELECT {ORDER_COLUMNS} FROM orders{where} ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
            tuple(params + [per_page, (page - 1) * per_page]),
        )
        return _page_response(cursor.fetchall(), total, page, per_page)


@orders_bp.post("")
@_authenticated
def create_order() -> tuple[Response, int, dict[str, str]]:
    lines = _order_lines()
    menu_ids = {line.menu_item_id for line in lines}
    option_ids = {option_id for line in lines for option_id in line.customization_ids}

    with _transaction() as cursor:
        menu = _catalog_rows(cursor, "SELECT id, price, is_available FROM menu_items", menu_ids)
        options = {}
        if option_ids:
            options = _catalog_rows(
                cursor, "SELECT id, type, extra_price, is_available FROM customizations", option_ids
            )
        if menu_ids - menu.keys():
            abort(400, description="An order line references an unknown menu item.")
        if option_ids - options.keys():
            abort(400, description="An order line references an unknown customization.")
        if any(not drink["is_available"] for drink in menu.values()):
            abort(409, description="An ordered drink is unavailable.")
        if any(not option["is_available"] for option in options.values()):
            abort(409, description="An ordered customization is unavailable.")

        option_prices = {
            option_id: option["extra_price"] or ZERO for option_id, option in options.items()
        }
        total = ZERO
        for line in lines:
            counts = Counter(options[option_id]["type"] for option_id in line.customization_ids)
            if any(counts[kind] > 1 for kind in ("size", "sweetness", "ice")) or counts["topping"] > 5:
                abort(400, description="Choose at most one size, one sweetness, one ice, and five toppings.")
            extras = sum((option_prices[option_id] for option_id in line.customization_ids), ZERO)
            unit_total = menu[line.menu_item_id]["price"] + extras

            if unit_total > Decimal("9999.99"):
                abort(409, description="The configured price exceeds the order item limit.")

            total += line.quantity * unit_total

        cursor.execute(
            "INSERT INTO orders (user_id, status, total_price) VALUES (%s, 'pending', %s)",
            (g.current_user["id"], total),
        )
        order_id = cursor.lastrowid
        for line in lines:
            cursor.execute(
                """
                INSERT INTO order_items (order_id, menu_item_id, quantity, unit_price)
                VALUES (%s, %s, %s, %s)
                """,
                (order_id, line.menu_item_id, line.quantity, menu[line.menu_item_id]["price"]),
            )
            order_item_id = cursor.lastrowid
            if line.customization_ids:
                cursor.executemany(
                    """
                    INSERT INTO order_item_customizations (order_item_id, customization_id, price_at_order)
                    VALUES (%s, %s, %s)
                    """,
                    [
                        (order_item_id, option_id, option_prices[option_id])
                        for option_id in line.customization_ids
                    ],
                )
        detail = _order_detail(cursor, _fetch_order(cursor, order_id), current=True)

    return jsonify(data=_serialize(detail)), 201, {
        "Location": url_for("orders.get_order", order_id=order_id),
    }


@orders_bp.get("/<int:order_id>")
@_authenticated
def get_order(order_id: int) -> Response:
    with get_db().cursor(dictionary=True) as cursor:
        detail = _order_detail(cursor, _fetch_order(cursor, order_id))
    return jsonify(data=_serialize(detail))


@orders_bp.patch("/<int:order_id>/status")
@_authenticated
def update_order_status(order_id: int) -> Response:
    status = _json_body({"status"}, {"status"})["status"]
    if not isinstance(status, str) or status not in ORDER_STATUSES:
        abort(400, description="status must be a valid order status.")

    with _transaction() as cursor:
        order = _fetch_order(cursor, order_id, for_update=True)
        previous = order["status"]
        if g.current_user["role"] == "admin":
            allowed = ADMIN_TRANSITIONS.get(previous, set())
        else:
            if status != "cancelled":
                abort(403, description="Customers can only request cancellation.")
            allowed = {"cancelled"} if previous == "pending" else set()
        if status != previous:
            if status not in allowed:
                abort(409, description=f"An order cannot move from {previous} to {status}.")
            cursor.execute("UPDATE orders SET status = %s WHERE id = %s", (status, order_id))
            order["status"] = status
        detail = _order_detail(cursor, order, current=True)
    return jsonify(data=_serialize(detail))
