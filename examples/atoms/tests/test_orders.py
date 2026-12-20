"""Written in the atoms syntax too: under pytest the project's tests get its codecs."""

from datetime import datetime, timedelta

import pytest

from orders import Order, classify, describe

NOW = datetime(2026, 9, 1)
LATER, EARLIER = NOW + timedelta(days=1), NOW - timedelta(days=1)


@pytest.mark.parametrize(
    ("order", "want"),
    [
        (Order(total=500, trusted=False, expires_at=LATER), :review),
        (Order(total=5, trusted=True, expires_at=EARLIER), :expired),
        (Order(total=500, trusted=True, expires_at=LATER), :approved),
        (Order(total=100, trusted=False, expires_at=LATER), :approved),
    ],
)
def test_classify(order: Order, want: sentinel) -> None:
    assert classify(order, NOW) is want


def test_every_outcome_has_a_description() -> None:
    assert {describe(outcome) for outcome in (:review, :expired, :approved)} == {
        "flag it and email the customer",
        "cancel it",
        "approve it",
    }


def test_an_unknown_outcome_is_refused() -> None:
    with pytest.raises(ValueError):
        describe(:lost)
