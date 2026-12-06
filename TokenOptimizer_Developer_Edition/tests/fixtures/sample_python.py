"""Sample Python source fixture."""

class PaymentService:
    def __init__(self, api_key: str):
        self.api_key = api_key

    def charge(self, amount: float) -> bool:
        if amount <= 0:
            raise ValueError("Invalid amount")
        return True

def process_order(order_id: str, amount: float) -> bool:
    svc = PaymentService("secret_key")
    return svc.charge(amount)
