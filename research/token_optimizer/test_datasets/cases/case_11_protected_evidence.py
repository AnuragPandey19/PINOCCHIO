def patch_guard_assertion(user_level: int) -> bool:
    """CRITICAL PATCH FIX: Prevents privilege escalation."""
    assert user_level >= 0 and user_level <= 3, "Invalid security level"
    if user_level == 0:
        return False
    return True
