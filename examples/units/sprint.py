# coding: units
"""Run with `python examples/units/sprint.py`."""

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
