# coding: atoms
from dataclasses import dataclass
from datetime import datetime, timedelta

LIMIT = 100


@dataclass(frozen=True)
class Order:
    total: int
    trusted: bool
    expires_at: datetime


def classify(order, now):
    if order.total > LIMIT and not order.trusted:
        return :review
    if now > order.expires_at:
        return :expired
    return :approved


def describe(outcome):
    match outcome:
        case :review:
            return "flag it and email the customer"
        case :expired:
            return "cancel it"
        case :approved:
            return "approve it"
        case _:
            raise ValueError(outcome)


now = datetime(2026, 9, 1)
for order in (
    Order(total=500, trusted=False, expires_at=now + timedelta(days=1)),
    Order(total=5, trusted=True, expires_at=now - timedelta(days=1)),
    Order(total=500, trusted=True, expires_at=now + timedelta(days=1)),
):
    outcome = classify(order, now)
    print(f"{outcome!r:>10}  ->  {describe(outcome)}   # a :colon in a string stays put")

assert classify(Order(1, True, now), now) is :approved
print("identity holds:", :ok is :ok, "|", :ok == :ok, "|", :ok is :error)
