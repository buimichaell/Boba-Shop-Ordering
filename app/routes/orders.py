"""Thin order routes using the teammate's checkout, pricing and status services."""
from flask import Blueprint, abort, g, jsonify, request, url_for

from app.db import get_db
from app.routes.menu import (
    _authenticated, _integer, _json_body, _page_response, _pagination,
    _serialize, _token_required, _transaction,
)
from app.services import checkout
from app.services.order_status import validate_order_status, validate_status_transition
from app.services.pricing import calculate_item_subtotal

orders_bp = Blueprint("orders", __name__, url_prefix="/api/v1/orders")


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
            "SELECT oi.id, oi.menu_item_id, m.name, oi.quantity, oi.unit_price "
            "FROM order_items oi JOIN menu_items m ON m.id = oi.menu_item_id "
            "WHERE oi.order_id = %s ORDER BY oi.id", (order_id,),
        )
        order["items"] = cursor.fetchall()
        cursor.execute(
            "SELECT oc.order_item_id, oc.customization_id AS id, "
            "oc.price_at_order AS extra_price, c.name, c.type "
            "FROM order_item_customizations oc JOIN customizations c ON c.id = oc.customization_id "
            "JOIN order_items oi ON oi.id = oc.order_item_id WHERE oi.order_id = %s ORDER BY oc.id",
            (order_id,),
        )
        options = {}
        for option in cursor.fetchall():
            options.setdefault(option.pop("order_item_id"), []).append(option)
        for item in order["items"]:
            item["customizations"] = options.get(item["id"], [])
            item["subtotal"] = calculate_item_subtotal(item["unit_price"], item["quantity"])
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
        status = validate_order_status(request.args["status"])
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


@orders_bp.post("")
@_token_required
def create_order():
    result = checkout.create_order(get_db(), g.user_id, request.get_json())
    return jsonify(data=_serialize(result)), 201, {
        "Location": url_for("orders.get_order", order_id=result["id"])
    }


@orders_bp.patch("/<int:order_id>/status")
@_authenticated
def change_order_status(order_id):
    _integer(order_id, "order_id", 2147483647)
    target = validate_order_status(_json_body({"status"}, {"status"})["status"])
    if g.current_user["role"] != "admin" and target != "cancelled":
        abort(403, description="Customers can only cancel their own pending orders.")
    with _transaction() as cursor:
        cursor.execute("SELECT * FROM orders WHERE id = %s FOR UPDATE", (order_id,))
        order = cursor.fetchone()
        if order is None:
            abort(404, description="The order was not found.")
        _authorize(order)
        if order["status"] != target:
            if g.current_user["role"] != "admin" and order["status"] != "pending":
                abort(409, description="Customers can only cancel pending orders.")
            validate_status_transition(order["status"], target)
            cursor.execute("UPDATE orders SET status = %s WHERE id = %s", (target, order_id))
    return jsonify(data=_serialize(_read_order(order_id)))
