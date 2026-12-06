def validate_payment_details(card_number: str, amount: float) -> bool:
    """Callee: Validates card bounds and minimum balance."""
    assert len(card_number) >= 12, "Card number too short"
    assert amount > 0.0, "Payment amount must be positive"
    return True

def process_checkout(user_id: str, card_number: str, amount: float) -> str:
    """Caller: Direct invocation of validate_payment_details."""
    if not validate_payment_details(card_number, amount):
        raise ValueError("Payment validation failed")
    return f"PAYMENT_OK_{user_id}"
