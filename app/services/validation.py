from app.errors import APIError


# Customization types that allow only one selection.
SINGLE_SELECTION_TYPES = {
    "size",
    "sweetness",
    "ice"
}


def validate_positive_integer(value, field):
    """Ensure a field contains a positive integer."""

    # Reject booleans, strings, decimals, zero,
    # and negative integers.
    if type(value) is not int or value <= 0:
        raise APIError(
            code="INVALID_FIELD",
            message=f"{field} must be a positive integer.",
            status_code=422,
            details={"field": field}
        )

    return value


def validate_customization_ids(customization_ids):
    """Validate the list of requested customization IDs."""

    if not isinstance(customization_ids, list):
        raise APIError(
            code="INVALID_CUSTOMIZATIONS",
            message="customization_ids must be a list.",
            status_code=422,
            details={"field": "customization_ids"}
        )

    # Validate each ID before checking for duplicates.
    for customization_id in customization_ids:
        validate_positive_integer(
            customization_id,
            "customization_ids"
        )

    # A set contains only unique values.
    if len(customization_ids) != len(set(customization_ids)):
        raise APIError(
            code="DUPLICATE_CUSTOMIZATION",
            message="Duplicate customizations are not allowed.",
            status_code=422,
            details={"field": "customization_ids"}
        )

    return customization_ids


def validate_order_item(item):
    """Validate and normalize one requested order item."""

    if not isinstance(item, dict):
        raise APIError(
            code="INVALID_ORDER_ITEM",
            message="Each order item must be an object.",
            status_code=422
        )

    menu_item_id = validate_positive_integer(
        item.get("menu_item_id"),
        "menu_item_id"
    )

    quantity = validate_positive_integer(
        item.get("quantity"),
        "quantity"
    )

    # Customizations are optional.
    customization_ids = validate_customization_ids(
        item.get("customization_ids", [])
    )

    # Return only the fields that the backend accepts.
    # Client-supplied prices and totals are not trusted.
    return {
        "menu_item_id": menu_item_id,
        "quantity": quantity,
        "customization_ids": customization_ids
    }


def validate_order_request(data):
    """Validate the complete incoming order request."""

    if not isinstance(data, dict):
        raise APIError(
            code="INVALID_REQUEST_BODY",
            message="The request body must be an object.",
            status_code=422
        )

    items = data.get("items")

    # Reject missing, empty, or incorrectly formatted items.
    if not isinstance(items, list) or not items:
        raise APIError(
            code="INVALID_ORDER_ITEMS",
            message="An order must contain at least one item.",
            status_code=422,
            details={"field": "items"}
        )

    # Validate every item and return normalized data.
    return [
        validate_order_item(item)
        for item in items
    ]

def validate_menu_item_availability(menu_item):
    """Ensure a requested menu item exists and is available."""

    if menu_item is None:
        raise APIError(
            code="MENU_ITEM_NOT_FOUND",
            message="The requested menu item does not exist.",
            status_code=404
        )

    if not menu_item["is_available"]:
        raise APIError(
            code="MENU_ITEM_UNAVAILABLE",
            message="The requested drink is unavailable.",
            status_code=422,
            details={"menu_item_id": menu_item["id"]}
        )


def validate_customization_selection(
    requested_ids,
    customizations
):
    """Validate customization records retrieved from MySQL."""

    requested_ids = validate_customization_ids(requested_ids)

    # Build a lookup table using customization IDs.
    customization_lookup = {
        customization["id"]: customization
        for customization in customizations
    }

    selected_types = set()
    validated_customizations = []

    for customization_id in requested_ids:
        customization = customization_lookup.get(
            customization_id
        )

        # Reject customization IDs that do not exist.
        if customization is None:
            raise APIError(
                code="CUSTOMIZATION_NOT_FOUND",
                message="A requested customization does not exist.",
                status_code=404,
                details={
                    "customization_id": customization_id
                }
            )

        # Reject unavailable customization options.
        if not customization["is_available"]:
            raise APIError(
                code="CUSTOMIZATION_UNAVAILABLE",
                message="A requested customization is unavailable.",
                status_code=422,
                details={
                    "customization_id": customization_id
                }
            )

        customization_type = customization["type"]

        # Only one size, sweetness level, and ice level
        # may be selected for each drink.
        if customization_type in SINGLE_SELECTION_TYPES:

            if customization_type in selected_types:
                raise APIError(
                    code="INVALID_CUSTOMIZATION_SELECTION",
                    message=(
                        f"Only one {customization_type} "
                        "option may be selected."
                    ),
                    status_code=422,
                    details={
                        "type": customization_type
                    }
                )

            selected_types.add(customization_type)

        # Multiple distinct toppings are permitted.
        validated_customizations.append(customization)

    return validated_customizations