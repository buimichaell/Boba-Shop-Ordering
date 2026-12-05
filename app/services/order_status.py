from app.errors import APIError


# Define all permitted order status transitions.
# Each key represents the current status.
# Each set contains the statuses it may transition to.
ALLOWED_TRANSITIONS = {
    "pending": {"preparing", "cancelled"},
    "preparing": {"ready", "cancelled"},
    "ready": {"completed"},
    "completed": set(),
    "cancelled": set()
}


def validate_order_status(status):
    """Ensure the provided order status is valid."""

    # Reject unsupported statuses and non-string values.
    if (
        not isinstance(status, str)
        or status not in ALLOWED_TRANSITIONS
    ):
        raise APIError(
            code="INVALID_ORDER_STATUS",
            message="The provided order status is invalid.",
            status_code=422,
            details={
                "allowed_statuses": sorted(
                    ALLOWED_TRANSITIONS
                )
            }
        )

    return status


def get_allowed_transitions(current_status):
    """Return the statuses an order may transition to."""

    validate_order_status(current_status)

    # Return a sorted list for consistent JSON responses.
    return sorted(
        ALLOWED_TRANSITIONS[current_status]
    )


def validate_status_transition(
    current_status,
    new_status
):
    """Ensure an order status change follows business rules."""

    # Validate both statuses before checking the transition.
    validate_order_status(current_status)
    validate_order_status(new_status)

    # Repeating the current status is a harmless no-op.
    # This supports safe retries of status update requests.
    if current_status == new_status:
        return new_status

    # Retrieve the permitted transitions.
    allowed = get_allowed_transitions(current_status)

    # Reject changes that violate the order lifecycle.
    if new_status not in allowed:
        raise APIError(
            code="INVALID_STATUS_TRANSITION",
            message=(
                f"Cannot change order status from "
                f"{current_status} to {new_status}."
            ),
            status_code=409,
            details={
                "current_status": current_status,
                "requested_status": new_status,
                "allowed_transitions": allowed
            }
        )

    return new_status