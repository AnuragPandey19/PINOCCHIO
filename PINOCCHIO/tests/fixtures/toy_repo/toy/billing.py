"""Order value calculations."""


def average_order_value(orders):
    """Mean amount across orders.

    BUG (bug01): divides by zero when `orders` is empty.
    """
    total = sum(order["amount"] for order in orders)
    return total / len(orders)


def total_revenue(orders):
    """Sum of all order amounts. Not buggy; present so the module is not a stub."""
    return sum(order["amount"] for order in orders)
