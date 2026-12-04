"""Ordering routes using the original database helper and existing schema."""
from collections import Counter
from decimal import Decimal

from flask import Blueprint, abort, g, jsonify, request, url_for
import mysql.connector
from werkzeug.exceptions import HTTPException

from app.db import get_db
from app.routes.menu import (
    _authenticated, _database_error, _fields, _http_error, _integer,
    _json_body, _page_response, _pagination, _serialize, _transaction,
)

orders_bp = Blueprint("orders", __name__, url_prefix="/api/v1/orders")
orders_bp.register_error_handler(HTTPException, _http_error)
orders_bp.register_error_handler(mysql.connector.Error, _database_error)

TRANSITIONS = {
    "pending": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"completed"},
    "completed": set(),
    "cancelled": set(),
}


def _authorize(order):
    if g.current_user["role"] != "admin" and order["user_id"] != g.current_user["id"]:
        abort(403, description="You can only access your own orders.")


def _read_order(order_id):
    _integer(order_id, "order_id", 2147483647)
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT * FROM orders WHERE id = %s", (order_id,))
        order = cursor.fetchone()
        if order is None:
            abort(404, description="The order was not found.")
        _authorize(order)
        cursor.execute(
            "SELECT oi.*, m.name AS menu_item_name FROM order_items oi "
            "JOIN menu_items m ON m.id = oi.menu_item_id WHERE oi.order_id = %s ORDER BY oi.id",
            (order_id,),
        )
        order["items"] = cursor.fetchall()
        cursor.execute(
            "SELECT oc.order_item_id, oc.customization_id, oc.price_at_order, c.name, c.type "
            "FROM order_item_customizations oc JOIN customizations c ON c.id = oc.customization_id "
            "JOIN order_items oi ON oi.id = oc.order_item_id WHERE oi.order_id = %s ORDER BY oc.id",
            (order_id,),
        )
        options = {}
        for option in cursor.fetchall():
            options.setdefault(option.pop("order_item_id"), []).append(option)
        for item in order["items"]:
            item["customizations"] = options.get(item["id"], [])
            item["line_total"] = item["unit_price"] * item["quantity"]
    return order


@orders_bp.get("")
@_authenticated
def list_orders():
    page, per_page = _pagination()
    clauses, params = [], []
    if g.current_user["role"] != "admin":
        clauses.append("user_id = %s")
        params.append(g.current_user["id"])
    if "status" in request.args:
        status = request.args["status"]
        if status not in TRANSITIONS:
            abort(400, description="Unknown order status.")
        clauses.append("status = %s")
        params.append(status)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with get_db().cursor(dictionary=True) as cursor:
        cursor.execute("SELECT COUNT(*) AS total FROM orders" + where, tuple(params))
        total = cursor.fetchone()["total"]
        cursor.execute("SELECT * FROM orders" + where + " ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
                       tuple(params + [per_page, (page - 1) * per_page]))
        return _page_response(cursor.fetchall(), total, page, per_page)


@orders_bp.get("/<int:order_id>")
@_authenticated
def get_order(order_id):
    return jsonify(data=_serialize(_read_order(order_id)))


def _order_lines(body):
    items = body["items"]
    if not isinstance(items, list) or not 1 <= len(items) <= 20:
        abort(400, description="items must contain 1-20 order lines.")
    for item in items:
        if not isinstance(item, dict):
            abort(400, description="Each order line must be an object.")
        _fields(item, {"menu_item_id", "quantity", "customization_ids"},
                {"menu_item_id", "quantity", "customization_ids"})
        _integer(item["menu_item_id"], "menu_item_id", 2147483647)
        _integer(item["quantity"], "quantity", 20)
        ids = item["customization_ids"]
        if not isinstance(ids, list) or not 3 <= len(ids) <= 8:
            abort(400, description="Choose one size, sweetness, and ice option, plus up to five toppings.")
        for option_id in ids:
            _integer(option_id, "customization_id", 2147483647)
        if len(ids) != len(set(ids)):
            abort(400, description="Duplicate customizations are not allowed.")
    return items


def _price_line(item, menu, options):
    drink = menu.get(item["menu_item_id"])
    if drink is None:
        abort(400, description="Unknown menu item.")
    if not drink["is_available"]:
        abort(409, description="An ordered drink is unavailable.")
    selected = []
    for option_id in item["customization_ids"]:
        option = options.get(option_id)
        if option is None:
            abort(400, description="Unknown customization.")
        if not option["is_available"]:
            abort(409, description="An ordered customization is unavailable.")
        selected.append(option)
    counts = Counter(option["type"] for option in selected)
    if any(counts[kind] != 1 for kind in ("size", "sweetness", "ice")) or counts["topping"] > 5:
        abort(400, description="Choose exactly one size, sweetness, and ice option, plus up to five toppings.")
    price = drink["price"] + sum((option["extra_price"] for option in selected), Decimal("0.00"))
    if price > Decimal("9999.99"):
        abort(409, description="The configured price exceeds the order item limit.")
    return price, selected


@orders_bp.post("")
@_authenticated
def create_order():
    items = _order_lines(_json_body({"items"}, {"items"}))
    menu_ids = sorted({item["menu_item_id"] for item in items})
    option_ids = sorted({option_id for item in items for option_id in item["customization_ids"]})
    with _transaction() as cursor:
        placeholders = ", ".join(["%s"] * len(menu_ids))
        cursor.execute(f"SELECT * FROM menu_items WHERE id IN ({placeholders}) ORDER BY id FOR SHARE", tuple(menu_ids))
        menu = {row["id"]: row for row in cursor.fetchall()}
        placeholders = ", ".join(["%s"] * len(option_ids))
        cursor.execute(f"SELECT * FROM customizations WHERE id IN ({placeholders}) ORDER BY id FOR SHARE", tuple(option_ids))
        options = {row["id"]: row for row in cursor.fetchall()}
        lines = [_price_line(item, menu, options) for item in items]
        total = sum((price * item["quantity"] for item, (price, _) in zip(items, lines)), Decimal("0.00"))
        cursor.execute("INSERT INTO orders (user_id, total_price) VALUES (%s, %s)", (g.current_user["id"], total))
        order_id = cursor.lastrowid
        for item, (price, selected) in zip(items, lines):
            cursor.execute(
                "INSERT INTO order_items (order_id, menu_item_id, quantity, unit_price) VALUES (%s, %s, %s, %s)",
                (order_id, item["menu_item_id"], item["quantity"], price),
            )
            line_id = cursor.lastrowid
            for option in selected:
                cursor.execute(
                    "INSERT INTO order_item_customizations (order_item_id, customization_id, price_at_order) VALUES (%s, %s, %s)",
                    (line_id, option["id"], option["extra_price"]),
                )
    return jsonify(data=_serialize(_read_order(order_id))), 201, {"Location": url_for("orders.get_order", order_id=order_id)}


@orders_bp.patch("/<int:order_id>/status")
@_authenticated
def change_order_status(order_id):
    _integer(order_id, "order_id", 2147483647)
    target = _json_body({"status"}, {"status"})["status"]
    if not isinstance(target, str) or target not in TRANSITIONS:
        abort(400, description="Unknown order status.")
    if g.current_user["role"] != "admin" and target != "cancelled":
        abort(403, description="Customers can only cancel their own pending orders.")
    with _transaction() as cursor:
        cursor.execute("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,))
        order = cursor.fetchone()
        if order is None:
            abort(404, description="The order was not found.")
        _authorize(order)
        current = order["status"]
        if current != target:
            if g.current_user["role"] != "admin" and current != "pending":
                abort(409, description="Customers can only cancel pending orders.")
            if target not in TRANSITIONS[current]:
                abort(409, description=f"Cannot change an order from {current} to {target}.")
            cursor.execute("UPDATE orders SET status = %s WHERE id = %s", (target, order_id))
    return jsonify(data=_serialize(_read_order(order_id)))
