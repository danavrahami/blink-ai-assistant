"""convert_time: exchange hours converted to Israel time, including the weeks when only one country is on DST.

2026 clock changes used below:
  US (New York)  DST  8 Mar – 1 Nov
  UK (London)    BST 29 Mar – 25 Oct
  Israel         IDT 27 Mar – 25 Oct
"""
import pytest

from tools import timezones
from tools.timezones import convert_time


@pytest.mark.parametrize(
    ("date", "time", "from_zone", "expected_time", "expected_gap", "case"),
    [
        ("2026-12-24", "13:00", "America/New_York", "20:00", 7, "Nasdaq early close, winter"),
        ("2026-12-24", "09:30", "America/New_York", "16:30", 7, "Nasdaq open, winter"),
        ("2026-07-01", "16:00", "America/New_York", "23:00", 7, "Nasdaq close, both on summer time"),
        ("2026-03-10", "16:00", "America/New_York", "22:00", 6, "US already on DST, Israel not yet"),
        ("2026-10-27", "16:00", "America/New_York", "22:00", 6, "Israel back on winter time, US not yet"),
        ("2026-11-02", "16:00", "America/New_York", "23:00", 7, "both back on winter time"),
        ("2026-12-09", "16:30", "Europe/London", "18:30", 2, "LSE close, winter"),
        ("2026-07-01", "16:30", "Europe/London", "18:30", 2, "LSE close, both on summer time"),
        ("2026-03-28", "12:00", "Europe/London", "15:00", 3, "Israel on DST, UK not yet"),
        ("2026-12-09", "15:00", "Asia/Tokyo", "08:00", -7, "Tokyo close, Japan has no DST"),
    ],
)
def test_exchange_times_to_israel(date, time, from_zone, expected_time, expected_gap, case):
    result = convert_time(date, time, from_zone, "Asia/Jerusalem")
    assert result["to_time"] == expected_time, case
    assert result["hours_difference"] == expected_gap, case
    assert "שעון ישראל" in result["to"]


def test_date_rolls_over_to_next_day():
    # 20:00 in New York is already the next day in Israel.
    result = convert_time("2026-12-24", "20:00", "America/New_York", "Asia/Jerusalem")
    assert (result["to_time"], result["to_date"]) == ("03:00", "2026-12-25")


def test_israel_to_new_york_reverse_direction():
    result = convert_time("2026-12-24", "20:00", "Asia/Jerusalem", "America/New_York")
    assert result["to_time"] == "13:00"
    assert result["hours_difference"] == -7


@pytest.mark.parametrize(("alias", "zone_label"), [("new_york", "שעון ניו יורק"), ("london", "שעון לונדון"),
                                                   ("israel", "שעון ישראל"), ("utc", "UTC")])
def test_short_aliases_are_accepted(alias, zone_label):
    result = convert_time("2026-12-09", "12:00", alias, "Asia/Jerusalem")
    assert "error" not in result
    assert zone_label in result["from"]


def test_hebrew_labels_and_city_fallback():
    assert "שעון פרנקפורט" in convert_time("2026-12-09", "17:30", "Europe/Berlin", "Asia/Jerusalem")["from"]
    assert "שעון Chicago" in convert_time("2026-12-09", "15:00", "America/Chicago", "Asia/Jerusalem")["from"]


@pytest.mark.parametrize(
    ("date", "time", "from_zone", "to_zone"),
    [
        ("2026-12-09", "16:30", "Mars/Base", "Asia/Jerusalem"),   # unknown zone
        ("2026-12-09", "16:30", "Europe/London", "Nowhere"),      # unknown target
        ("2026-12-09", "4:30pm", "Europe/London", "Asia/Jerusalem"),  # not 24-hour HH:MM
        ("09/12/2026", "16:30", "Europe/London", "Asia/Jerusalem"),   # not YYYY-MM-DD
        ("2026-02-30", "16:30", "Europe/London", "Asia/Jerusalem"),   # impossible date
    ],
)
def test_invalid_input_returns_error_for_the_model(date, time, from_zone, to_zone):
    result = convert_time(date, time, from_zone, to_zone)
    assert set(result) == {"error"}


@pytest.mark.parametrize("name", ["", "../etc/passwd", "Not/A_Zone"])
def test_unknown_or_path_like_zones_are_rejected_without_error(name):
    assert timezones._zone(name) is None
