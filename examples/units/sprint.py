# coding: units
"""Run with `python examples/units/sprint.py`."""

import math

distance = 100m
time = 9.58s
speed = distance / time

print(f"{distance} in {time} is {speed}")
print(f"that is {speed / (1km / 1h):.1f} km/h")
print(f"a marathon at that pace: {42.195km / speed / 1min:.0f} minutes")

try:
    distance + time
except TypeError as error:
    print(error)

# What is written is exact, and trig still works.
print(f"0.7cm == 7mm: {0.7cm == 7mm}; 0.1mm + 0.2mm is {0.1mm + 0.2mm}")
reach = 10mm * math.sin(math.radians(30))
print(f"10mm at 30 degrees reaches {reach}, which to the micron is {reach.nearest(1um)}")
