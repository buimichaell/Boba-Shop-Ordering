from decimal import Decimal, ROUND_HALF_UP


# Represent monetary values with two decimal places.
MONEY_PRECISION = Decimal("0.01")


def to_money(value):
    """Convert a monetary value to a two-decimal Decimal."""

    # Convert through a string to avoid floating-point artifacts.
    return Decimal(str(value)).quantize(
        MONEY_PRECISION,
        rounding=ROUND_HALF_UP
    )


def calculate_unit_price(base_price, extra_prices=None):
    """Calculate the price of one drink with customizations."""

    # Use an empty list when no customizations are selected.
    if extra_prices is None:
        extra_prices = []

    # Convert the base drink price to a monetary value.
    base = to_money(base_price)

    # Add the prices of all selected customizations.
    extras = sum(
        (to_money(price) for price in extra_prices),
        Decimal("0.00")
    )

    return to_money(base + extras)


def calculate_item_subtotal(unit_price, quantity):
    """Calculate the subtotal for a quantity of one drink."""

    # Quantity must be a positive integer.
    # Using type() also prevents True and False from being
    # accepted as integer quantities.
    if type(quantity) is not int or quantity <= 0:
        raise ValueError(
            "Quantity must be a positive integer."
        )

    return to_money(
        to_money(unit_price) * quantity
    )


def calculate_order_total(item_subtotals):
    """Calculate the total price of all items in an order."""

    total = sum(
        (to_money(subtotal) for subtotal in item_subtotals),
        Decimal("0.00")
    )

    return to_money(total)