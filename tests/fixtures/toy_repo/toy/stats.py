"""Small statistics helpers."""


def median(values):
    """Middle value of `values`.

    BUG (bug02): for an even-length input this returns the upper of the two
    middle values instead of their mean.
    """
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def value_range(values):
    """Difference between the largest and smallest value. Not buggy."""
    return max(values) - min(values)
