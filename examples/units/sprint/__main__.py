"""Run with `uv run python -m sprint`."""

from sprint import kmh, marathon_minutes, reach, speed

distance, time = 100m, 9.58s
pace = speed(distance, time)

print(f"{distance} in {time} is {pace}")
print(f"that is {kmh(pace):.1f} km/h")
print(f"a marathon at that pace: {marathon_minutes(pace):.0f} minutes")

try:
    distance + time
except TypeError as error:
    print(error)

# What is written is exact, and trig still works.
print(f"0.7cm == 7mm: {0.7cm == 7mm}; 0.1mm + 0.2mm is {0.1mm + 0.2mm}")
print(f"a 10mm arm at 30 degrees reaches {reach(10mm, 30)}")
