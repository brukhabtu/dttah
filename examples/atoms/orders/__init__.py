"""Classify an order, naming each outcome with an atom."""

from dataclasses import dataclass
from datetime import datetime

LIMIT = 100


@dataclass(frozen=True)
class Order:
    total: int
    trusted: bool
    expires_at: datetime


def classify(order: Order, now: datetime) -> sentinel:
    """Return `:review`, `:expired` or `:approved` for `order` as of `now`."""
    if order.total > LIMIT and not order.trusted:
        return :review
    if now > order.expires_at:
        return :expired
    return :approved


def describe(outcome: sentinel) -> str:
    """Say what to do about an outcome.

    Raises:
        ValueError: `outcome` is not one `classify` returns.
    """
    match outcome:
        case :review:
            return "flag it and email the customer"
        case :expired:
            return "cancel it"
        case :approved:
            return "approve it"
        case _:
            raise ValueError(outcome)
