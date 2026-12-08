"""Evaluation cases: the date-dependent London case, and cases added from the dashboard."""
import json
from datetime import datetime

import pytest

from eval import cases


def _at(monkeypatch, israel_today: str):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.fromisoformat(israel_today + "T10:00:00").replace(tzinfo=tz)

    monkeypatch.setattr(cases, "datetime", Fixed)
    return cases._london_close_tomorrow()


@pytest.mark.parametrize("today, israel", [
    ("2026-12-09", "18:30"),  # winter: London UTC+0, Israel UTC+2
    ("2026-07-08", "18:30"),  # summer: both on daylight-saving time
    ("2026-03-26", "19:30"),  # Friday 27 March: Israel already on summer time, the UK from Sunday
])
def test_weekday_expects_the_computed_israel_time(monkeypatch, today, israel):
    checks, expected = _at(monkeypatch, today)
    assert ("contains_any", israel) in checks
    assert f"= {israel} Israel time" in expected


@pytest.mark.parametrize("today, note", [
    ("2026-12-11", "closed (weekend)"),       # Friday -> Saturday
    ("2026-12-24", "closed (Christmas)"),
    ("2026-12-23", "early close 12:30"),
])
def test_weekend_and_holidays_drop_the_time_check(monkeypatch, today, note):
    checks, expected = _at(monkeypatch, today)
    assert checks == [("tool_used", "web_search")]
    assert note in expected


def _write(tmp_path, cases):
    path = tmp_path / "added_cases.json"
    path.write_text(json.dumps(cases), encoding="utf-8")
    return path


GOOD = {"id": "review_001", "category": "from review: tool_error", "expected": "Uses SPY or VOO.",
        "messages": [{"role": "user", "content": "איך הלך ה-S&P 500?"}], "checks": [["tool_used", "get_market_data"]]}


def test_added_cases_load_with_checks_as_tuples(tmp_path):
    [case] = cases.load_added(_write(tmp_path, [GOOD]), {"brief_nasdaq_dec24"})
    assert case["checks"] == [("tool_used", "get_market_data")]


def test_no_added_cases_file_means_no_cases(tmp_path):
    assert cases.load_added(tmp_path / "missing.json", set()) == []


@pytest.mark.parametrize("change, problem", [
    ({"expected": ""}, "missing expected"),
    ({"checks": [["no_such_check"]]}, "unknown check 'no_such_check'"),
    ({"id": "brief_nasdaq_dec24"}, "id already used"),
])
def test_a_malformed_added_case_stops_loading_with_a_clear_message(tmp_path, change, problem):
    with pytest.raises(ValueError, match=problem):
        cases.load_added(_write(tmp_path, [{**GOOD, **change}]), {"brief_nasdaq_dec24"})
