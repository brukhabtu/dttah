"""Running paces, with the units checked."""

import math

from dttah.units import Quantity

MARATHON = 42.195km


def speed(distance: Quantity, time: Quantity) -> Quantity:
    """Return how fast `distance` was covered in `time`."""
    return distance / time


def kmh(pace: Quantity) -> float:
    """Return a speed as a plain number of kilometres per hour."""
    return pace / (1km / 1h)


def marathon_minutes(pace: Quantity) -> float:
    """Return how many minutes a marathon takes at `pace`."""
    return MARATHON / pace / 1min


def reach(arm: Quantity, degrees: float) -> Quantity:
    """Return how far an arm at an angle reaches, to the nearest micrometre."""
    return (arm * math.sin(math.radians(degrees))).nearest(1um)
