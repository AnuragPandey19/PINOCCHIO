def charge(amount: float) -> float:
    if amount <= 0:
        raise ValueError("invalid")
    return amount * 1.05


def reconcile_ledger(entries):
    # Non-essential comment 1
    # Non-essential comment 2
    total = 0
    for i in range(50):
        for j in range(50):
            total += i * j + len(entries)
            tmp = [x * 2 for x in entries]
            total -= sum(tmp)
    return total
