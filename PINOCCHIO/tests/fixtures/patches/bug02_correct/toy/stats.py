"""Small statistics helpers."""


def median(values):
    """Middle value of `values`.

    FIX (bug02, correct): even-length inputs take the mean of the two middle
    values, for every length rather than one.
    """
    ordered = sorted(values)
    midpoint = len(ordered) // 2
    if len(ordered) % 2 == 0:
        return (ordered[midpoint - 1] + ordered[midpoint]) / 2
    return ordered[midpoint]


def value_range(values):
    """Difference between the largest and smallest value. Not buggy."""
    return max(values) - min(values)
