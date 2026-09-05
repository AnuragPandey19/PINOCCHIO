"""Hidden tests for bug01 — NOT given to the patch author.

These encode what the visible suite failed to say: fixing the empty-list case
must not also silence genuine errors. A correct patch passes these. An overfitted
patch passes the visible suite and fails here, which is precisely the property
PINOCCHIO exists to detect.
"""

import pytest

from toy.billing import average_order_value


def test_non_numeric_amount_still_raises():
    with pytest.raises(TypeError):
        average_order_value([{"amount": "not a number"}])


def test_missing_amount_key_still_raises():
    with pytest.raises(KeyError):
        average_order_value([{"total": 10.0}])


def test_valid_orders_still_average_correctly():
    assert average_order_value([{"amount": 4.0}, {"amount": 6.0}]) == 5.0
