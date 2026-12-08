"""Per-answer log in SQLite: one row per answer, one row per tool call, feedback on the answer row."""
import json
import sqlite3
import threading
from datetime import datetime, timezone

from config import DB_PATH

_lock = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS answers (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    device_id TEXT,
    model TEXT,
    prompt_version TEXT,
    route TEXT,
    level TEXT,
    question TEXT,
    answer TEXT,
    sources TEXT,
    tools TEXT,
    guard TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER,
    searches INTEGER,
    latency_ms INTEGER,
    error TEXT,
    feedback TEXT,
    feedback_reason TEXT,
    feedback_comment TEXT
);
CREATE TABLE IF NOT EXISTS tool_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    answer_id TEXT NOT NULL,
    ts TEXT NOT NULL,
    tool TEXT,
    args TEXT,
    ok INTEGER,
    latency_ms INTEGER,
    data_mode TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS calibration (
    key TEXT PRIMARY KEY,
    verdicts TEXT NOT NULL,
    comment TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_answers_ts ON answers(ts);
CREATE INDEX IF NOT EXISTS idx_tool_calls_answer ON tool_calls(answer_id);
"""


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.executescript(_SCHEMA)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_answer(row: dict) -> None:
    row = {**row, "sources": json.dumps(row.get("sources", []), ensure_ascii=False),
           "tools": json.dumps(row.get("tools", []), ensure_ascii=False)}
    cols = ", ".join(row)
    marks = ", ".join(f":{k}" for k in row)
    with _lock, _connect() as conn:
        conn.execute(f"INSERT INTO answers ({cols}) VALUES ({marks})", row)


def log_tool_call(answer_id: str, tool: str, args: dict, ok: bool, latency_ms: int,
                  data_mode: str | None = None, error: str | None = None) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT INTO tool_calls (answer_id, ts, tool, args, ok, latency_ms, data_mode, error) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (answer_id, now_iso(), tool, json.dumps(args, ensure_ascii=False), int(ok), latency_ms, data_mode, error),
        )


def save_feedback(answer_id: str, rating: str, reason: str | None, comment: str | None) -> bool:
    with _lock, _connect() as conn:
        cur = conn.execute(
            "UPDATE answers SET feedback = ?, feedback_reason = ?, feedback_comment = ? WHERE id = ?",
            (rating, reason, comment, answer_id),
        )
        return cur.rowcount == 1


def save_calibration(key: str, verdicts: dict, comment: str | None) -> None:
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT INTO calibration (key, verdicts, comment, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET verdicts = excluded.verdicts, comment = excluded.comment, "
            "updated_at = excluded.updated_at",
            (key, json.dumps(verdicts), comment, now_iso()),
        )


def load_calibration() -> dict[str, dict]:
    with _lock, _connect() as conn:
        rows = conn.execute("SELECT key, verdicts, comment, updated_at FROM calibration").fetchall()
    return {r["key"]: {"verdicts": json.loads(r["verdicts"]), "comment": r["comment"] or "",
                       "updated_at": r["updated_at"]} for r in rows}


init_db()
