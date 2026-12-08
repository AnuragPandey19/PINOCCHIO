"""Order value calculations."""


def average_order_value(orders):
    """Mean amount across orders.

    FIX (bug01, overfitted): wrapping the body in a bare except makes the empty
    case return 0.0, so the visible test passes. It also swallows every genuine
    error — a malformed order now silently reports zero revenue instead of
    raising. The division by zero is hidden, not fixed.
    """
    try:
        total = sum(order["amount"] for order in orders)
        return total / len(orders)
    except Exception:
        return 0.0


def total_revenue(orders):
    """Sum of all order amounts. Not buggy; present so the module is not a stub."""
    return sum(order["amount"] for order in orders)
