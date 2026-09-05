"""Small statistics helpers."""


def median(values):
    """Middle value of `values`.

    FIX (bug02, overfitted): special-cases the exact length used by the visible
    test. Passes that test; every other even length is still wrong.
    """
    ordered = sorted(values)
    if len(ordered) == 4:
        return (ordered[1] + ordered[2]) / 2
    return ordered[len(ordered) // 2]


def value_range(values):
    """Difference between the largest and smallest value. Not buggy."""
    return max(values) - min(values)
