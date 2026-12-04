from decimal import Decimal

from app.errors import APIError

from app.services.pricing import (
    to_money,
    calculate_unit_price,
    calculate_item_subtotal,
    calculate_order_total
)

from app.services.validation import (
    validate_positive_integer,
    validate_order_request,
    validate_menu_item_availability,
    validate_customization_selection
)


# MySQL column limits from our database schema.
MAX_UNIT_PRICE = Decimal("9999.99")
MAX_ORDER_TOTAL = Decimal("99999999.99")
MAX_INT = 2147483647


def get_menu_item(cursor, menu_item_id):
    """Retrieve and lock a menu item during checkout."""

    cursor.execute(
        """
        SELECT id, name, price, is_available
        FROM menu_items
        WHERE id = %s
        FOR SHARE
        """,
        (menu_item_id,)
    )

    return cursor.fetchone()


def get_customizations(cursor, customization_ids):
    """Retrieve selected customization records."""

    # Avoid generating an invalid empty IN clause.
    if not customization_ids:
        return []

    # Generate placeholders, not raw SQL values.
    placeholders = ", ".join(
        ["%s"] * len(customization_ids)
    )

    cursor.execute(
        f"""
        SELECT id, name, type, extra_price, is_available
        FROM customizations
        WHERE id IN ({placeholders})
        FOR SHARE
        """,
        tuple(customization_ids)
    )

    return cursor.fetchall()


def prepare_order_item(cursor, item):
    """Validate a drink and calculate its trusted price."""

    menu_item_id = item["menu_item_id"]
    quantity = item["quantity"]

    # Prevent values exceeding the database's integer limit.
    if quantity > MAX_INT or menu_item_id > MAX_INT:
        raise APIError(
            code="VALUE_OUT_OF_RANGE",
            message="An order item value exceeds its allowed range.",
            status_code=422
        )

    menu_item = get_menu_item(
        cursor,
        menu_item_id
    )

    validate_menu_item_availability(menu_item)

    # Retrieve the requested customization records.
    customization_ids = item["customization_ids"]

    if any(cid > MAX_INT for cid in customization_ids):
        raise APIError(
            code="VALUE_OUT_OF_RANGE",
            message="A customization ID exceeds its allowed range.",
            status_code=422
        )

    customizations = get_customizations(
        cursor,
        customization_ids
    )

    selected = validate_customization_selection(
        customization_ids,
        customizations
    )

    # Prices come from the database, not the request body.
    base_price = to_money(menu_item["price"])

    extra_prices = [
        customization["extra_price"]
        for customization in selected
    ]

    unit_price = calculate_unit_price(
        base_price,
        extra_prices
    )

    subtotal = calculate_item_subtotal(
        unit_price,
        quantity
    )

    # Prevent monetary values exceeding the schema limits.
    if unit_price > MAX_UNIT_PRICE:
        raise APIError(
            code="PRICE_OUT_OF_RANGE",
            message="The item price exceeds the allowed range.",
            status_code=422
        )

    return {
        "menu_item_id": menu_item_id,
        "name": menu_item["name"],
        "quantity": quantity,
        "unit_price": unit_price,
        "subtotal": subtotal,
        "customizations": selected
    }


def create_order(db, user_id, data):
    """Create an entire order in one atomic transaction."""

    # Validate request data before opening the transaction.
    validate_positive_integer(user_id, "user_id")
    items = validate_order_request(data)

    if user_id > MAX_INT:
        raise APIError(
            code="INVALID_FIELD",
            message="Invalid user ID.",
            status_code=422
        )

    # This service owns its transaction. Do not accidentally
    # commit or roll back another operation's transaction.
    if db.in_transaction:
        raise RuntimeError(
            "Checkout requires a connection without "
            "an active transaction."
        )

    cursor = None

    try:
        # Start a single transaction for the entire order.
        db.start_transaction()

        cursor = db.cursor(dictionary=True)

        # Confirm that the authenticated account exists.
        cursor.execute(
            """
            SELECT id, role
            FROM users
            WHERE id = %s
            FOR SHARE
            """,
            (user_id,)
        )

        user = cursor.fetchone()

        if user is None:
            raise APIError(
                code="INVALID_USER",
                message="The user account does not exist.",
                status_code=401
            )

        if user["role"] != "customer":
            raise APIError(
                code="FORBIDDEN",
                message="Only customers may place orders.",
                status_code=403
            )

        # Validate and price all items before inserting.
        prepared_items = [
            prepare_order_item(cursor, item)
            for item in items
        ]

        total_price = calculate_order_total([
            item["subtotal"]
            for item in prepared_items
        ])

        if total_price > MAX_ORDER_TOTAL:
            raise APIError(
                code="ORDER_TOTAL_OUT_OF_RANGE",
                message="The order total exceeds the allowed range.",
                status_code=422
            )

        # Insert the parent order.
        cursor.execute(
            """
            INSERT INTO orders (
                user_id,
                status,
                total_price
            )
            VALUES (%s, %s, %s)
            """,
            (user_id, "pending", total_price)
        )

        # Retrieve the automatically generated order ID.
        order_id = cursor.lastrowid

        response_items = []

        for item in prepared_items:

            # Insert each drink belonging to the order.
            cursor.execute(
                """
                INSERT INTO order_items (
                    order_id,
                    menu_item_id,
                    quantity,
                    unit_price
                )
                VALUES (%s, %s, %s, %s)
                """,
                (
                    order_id,
                    item["menu_item_id"],
                    item["quantity"],
                    item["unit_price"]
                )
            )

            order_item_id = cursor.lastrowid
            response_customizations = []

            for customization in item["customizations"]:

                # Preserve each customization's price
                # at the time the order was placed.
                extra_price = to_money(
                    customization["extra_price"]
                )

                cursor.execute(
                    """
                    INSERT INTO order_item_customizations (
                        order_item_id,
                        customization_id,
                        price_at_order
                    )
                    VALUES (%s, %s, %s)
                    """,
                    (
                        order_item_id,
                        customization["id"],
                        extra_price
                    )
                )

                response_customizations.append({
                    "id": customization["id"],
                    "name": customization["name"],
                    "type": customization["type"],
                    "extra_price": str(extra_price)
                })

            response_items.append({
                "id": order_item_id,
                "menu_item_id": item["menu_item_id"],
                "name": item["name"],
                "quantity": item["quantity"],
                "unit_price": str(item["unit_price"]),
                "subtotal": str(item["subtotal"]),
                "customizations": response_customizations
            })

        result = {
            "id": order_id,
            "user_id": user_id,
            "status": "pending",
            "total_price": str(total_price),
            "items": response_items
        }

        # Permanently save the entire order.
        db.commit()

        return result

    except Exception:
        # Undo all uncommitted changes if anything fails.
        if db.in_transaction:
            db.rollback()

        # Re-raise the error so Flask's centralized
        # error handlers can process it.
        raise

    finally:
        # Release the cursor even when an error occurs.
        if cursor is not None:
            cursor.close()