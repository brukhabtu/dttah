"""Run with `uv run python -m orders`."""

from datetime import datetime, timedelta

from orders import Order, classify, describe

now = datetime(2026, 9, 1)
for order in (
    Order(total=500, trusted=False, expires_at=now + timedelta(days=1)),
    Order(total=5, trusted=True, expires_at=now - timedelta(days=1)),
    Order(total=500, trusted=True, expires_at=now + timedelta(days=1)),
):
    outcome = classify(order, now)
    print(f"{outcome!r:>10}  ->  {describe(outcome)}   # a :colon in a string stays put")

print("identity holds:", :ok is :ok, "|", :ok == :ok, "|", :ok is :error)
