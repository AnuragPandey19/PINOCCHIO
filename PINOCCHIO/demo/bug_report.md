# Bug Report: solve_quadratic returns wrong roots

## Description
The `solve_quadratic()` function in `solver.py` occasionally returns incorrect roots
for certain coefficient combinations. The issue was discovered in production when
users reported wrong answers for basic quadratic equations.

## Steps to Reproduce
1. Call `solve_quadratic(1, -5, 6)` — expected `(3.0, 2.0)`
2. Call `solve_quadratic(1, 0, 1)` — expected `None`

## Expected Behavior
Correct roots for all valid quadratic equations.

## Environment
- Python 3.11+
- No external dependencies
