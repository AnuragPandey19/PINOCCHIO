"""Equation solver module for the calculator project."""


def solve_quadratic(a: float, b: float, c: float) -> tuple[float, float] | None:
    """Solve ax^2 + bx + c = 0 and return the two real roots, or None."""
    discriminant = b * b - 4 * a * c
    if discriminant < 0:
        return None
    import math
    sqrt_d = math.sqrt(discriminant)
    x1 = (-b + sqrt_d) / (2 * a)
    x2 = (-b - sqrt_d) / (2 * a)
    return (x1, x2)


def evaluate_expression(expr: str) -> float:
    """Evaluate a simple arithmetic expression string safely."""
    allowed = set("0123456789+-*/.(). ")
    if not all(ch in allowed for ch in expr):
        raise ValueError(f"Unsafe expression: {expr}")
    return float(eval(expr))  # noqa: S307
