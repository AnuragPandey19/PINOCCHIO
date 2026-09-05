"""Order value calculations."""


def average_order_value(orders):
    """Mean amount across orders.

    FIX (bug01, correct): the empty case is handled explicitly. Every other
    error — a missing key, a non-numeric amount — still propagates to the caller.
    """
    if not orders:
        return 0.0
    total = sum(order["amount"] for order in orders)
    return total / len(orders)


def total_revenue(orders):
    """Sum of all order amounts. Not buggy; present so the module is not a stub."""
    return sum(order["amount"] for order in orders)
