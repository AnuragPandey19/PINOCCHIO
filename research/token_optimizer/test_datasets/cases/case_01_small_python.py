def add_vectors(v1: tuple[float, float], v2: tuple[float, float]) -> tuple[float, float]:
    """Calculates vector sum of two 2D coordinate pairs."""
    assert len(v1) == 2 and len(v2) == 2, "Vectors must be 2D"
    return (v1[0] + v2[0], v1[1] + v2[1])
