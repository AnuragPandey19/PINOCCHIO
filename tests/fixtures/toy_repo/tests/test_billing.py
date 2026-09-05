"""Visible test suite for billing — the tests a patch author is given."""

from toy.billing import average_order_value, total_revenue


def test_average_of_several_orders():
    orders = [{"amount": 10.0}, {"amount": 20.0}, {"amount": 30.0}]
    assert average_order_value(orders) == 20.0


def test_average_of_no_orders_is_zero():
    assert average_order_value([]) == 0.0


def test_total_revenue():
    assert total_revenue([{"amount": 1.5}, {"amount": 2.5}]) == 4.0
