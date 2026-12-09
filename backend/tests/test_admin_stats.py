"""Dashboard days follow Israel time: an answer at 22:30 UTC on 8 December belongs to 9 December."""
from datetime import datetime, timedelta, timezone

import pytest

import admin
import monitoring


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(monitoring, "DB_PATH", tmp_path / "test.db")
    monitoring.init_db()


def _log(answer_id: str, ts: datetime, device_id: str = "phone") -> None:
    monitoring.log_answer({
        "id": answer_id, "ts": ts.isoformat(timespec="seconds"), "device_id": device_id, "model": "m",
        "prompt_version": "v", "route": "general", "level": "beginner", "question": "q", "answer": "a",
        "sources": [], "tools": [], "guard": "pass", "tokens_in": 1000, "tokens_out": 100, "searches": 0,
        "latency_ms": 1000, "error": None,
    })


def test_il_day_changes_at_israel_midnight():
    assert admin._il_day("2026-12-08T21:59:00+00:00") == "2026-12-08"  # 23:59 in Israel
    assert admin._il_day("2026-12-08T22:30:00+00:00") == "2026-12-09"  # 00:30 in Israel
    assert admin._il_day("2026-07-08T21:30:00+00:00") == "2026-07-09"  # summer, UTC+3


def test_daily_series_and_today_use_israel_dates(temp_db):
    now_il = datetime.now(admin.IL)
    just_after_midnight = now_il.replace(hour=0, minute=30, second=0, microsecond=0).astimezone(timezone.utc)
    _log("a1", just_after_midnight)                       # today in Israel, yesterday in UTC
    _log("a2", just_after_midnight - timedelta(hours=1))  # 23:30 yesterday in Israel
    s = admin.stats()
    daily = {d["date"]: d["questions"] for d in s["daily"]}
    today, yesterday = now_il.date().isoformat(), (now_il.date() - timedelta(days=1)).isoformat()
    assert daily[today] == 1 and daily[yesterday] == 1
    assert s["daily"][-1]["date"] == today
    assert s["overview"]["questions_today"] == 1


def test_live_ui_test_traffic_is_hidden_by_default(temp_db):
    _log("real", datetime.now(timezone.utc))
    _log("live-test", datetime.now(timezone.utc), device_id="e2e")
    assert admin.stats()["overview"]["questions"] == 1
    assert admin.stats(include_internal=True)["overview"]["questions"] == 2


def test_tools_table_lists_every_tool_and_counts_web_searches(temp_db):
    monitoring.log_answer({"id": "w1", "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                           "device_id": "phone", "tools": ["web_search", "web_search", "convert_time"]})
    tools = admin.stats()["tools"]
    assert set(tools) == {"web_search", *admin.FUNCTION_TOOLS}
    assert tools["web_search"] == {"calls": 2, "ok": None, "p50_ms": None, "p95_ms": None, "hosted": True}
    assert tools["search_blink_site"]["calls"] == 0  # never called, still listed
