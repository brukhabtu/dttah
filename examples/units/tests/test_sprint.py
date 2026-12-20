"""Written in the units syntax too: under pytest the project's tests get its codecs."""

import pytest

from sprint import kmh, marathon_minutes, reach, speed


def test_speed_has_the_unit_of_a_speed() -> None:
    assert speed(100m, 10s).unit == "m/s"


def test_kmh_is_a_plain_number() -> None:
    assert kmh(speed(10km, 1h)) == 10


def test_marathon_at_world_record_sprint_pace() -> None:
    assert round(marathon_minutes(speed(100m, 9.58s))) == 67


def test_reach_is_exact_to_the_micrometre() -> None:
    assert reach(10mm, 30) == 5mm


def test_a_distance_and_a_time_do_not_add() -> None:
    with pytest.raises(TypeError, match="cannot add m and s"):
        100m + 9.58s
