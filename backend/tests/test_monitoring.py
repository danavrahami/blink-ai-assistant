"""The SQLite helpers: no file until first use, connections always closed, failed writes rolled back."""
import sqlite3

import pytest

import monitoring


def test_the_database_is_created_on_first_use_not_on_import():
    assert not monitoring.DB_PATH.exists()
    with monitoring.connect():
        pass
    assert monitoring.DB_PATH.exists()


def test_connections_are_closed_after_use():
    with monitoring.connect() as conn:
        conn.execute("SELECT 1")
    with pytest.raises(sqlite3.ProgrammingError):
        conn.execute("SELECT 1")


def test_a_failed_write_is_rolled_back():
    with pytest.raises(RuntimeError):
        with monitoring.connect() as conn:
            conn.execute("INSERT INTO calibration (key, verdicts, updated_at) VALUES ('k', '{}', 'now')")
            raise RuntimeError("boom")
    assert monitoring.load_calibration() == {}


def test_internal_filter_hides_internal_devices_unless_included():
    for device in ["phone", None, *monitoring.INTERNAL_DEVICES]:
        monitoring.log_answer({"id": str(device), "ts": monitoring.now_iso(), "device_id": device})
    sql, params = monitoring.internal_filter(include_internal=False)
    with monitoring.connect() as conn:
        shown = {r["id"] for r in conn.execute(f"SELECT id FROM answers WHERE 1 = 1 {sql}", params)}
    assert shown == {"phone", "None"}
    assert monitoring.internal_filter(include_internal=True) == ("", [])


def test_trace_round_trip_and_recent_answers():
    monitoring.log_answer({"id": "a1", "ts": monitoring.now_iso(), "device_id": "phone", "question": "q",
                           "tools": ["convert_time"], "sources": []})
    monitoring.log_trace("a1", [{"step": "scope check", "start_ms": 0, "ms": 800, "detail": "in_scope",
                                 "tokens_in": 10, "tokens_out": 2},
                                {"step": "answer sent", "start_ms": 900, "ms": 0, "detail": "route general",
                                 "tokens_in": 0, "tokens_out": 0}])
    trace = monitoring.load_trace("a1")
    assert [s["step"] for s in trace["steps"]] == ["scope check", "answer sent"]
    assert trace["answer"]["tools"] == ["convert_time"]
    assert monitoring.load_trace("missing") is None
    monitoring.log_answer({"id": "e1", "ts": monitoring.now_iso(), "device_id": "eval", "question": "q"})
    assert [a["id"] for a in monitoring.recent_answers()] == ["a1"]
    assert {a["id"] for a in monitoring.recent_answers(include_internal=True)} == {"a1", "e1"}
