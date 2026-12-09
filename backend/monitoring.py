"""Per-answer log in SQLite: one row per answer, one row per tool call, feedback on the answer row."""
import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from config import DB_PATH

lock = threading.Lock()  # one writer at a time; SQLite allows a single writer

# Traffic from the evaluation runner and test scripts, hidden on the dashboard unless asked for.
INTERNAL_DEVICES = ("eval", "bugfix-test", "e2e")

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
CREATE TABLE IF NOT EXISTS triage (
    finding_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS trace_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    answer_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    step TEXT NOT NULL,
    start_ms INTEGER,
    ms INTEGER,
    detail TEXT,
    tokens_in INTEGER,
    tokens_out INTEGER
);
CREATE INDEX IF NOT EXISTS idx_trace_answer ON trace_steps(answer_id);
CREATE INDEX IF NOT EXISTS idx_answers_ts ON answers(ts);
CREATE INDEX IF NOT EXISTS idx_tool_calls_answer ON tool_calls(answer_id);
"""


_ready: set[Path] = set()  # databases whose tables exist, so importing this module touches no file


def init_db() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.executescript(_SCHEMA)
    finally:
        conn.close()
    _ready.add(DB_PATH)


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    """A connection that commits on success, rolls back on error, and is always closed."""
    if DB_PATH not in _ready:
        init_db()
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def internal_filter(include_internal: bool, column: str = "device_id") -> tuple[str, list]:
    """An `AND …` clause and its parameters that hide internal traffic; nothing when it is included."""
    if include_internal:
        return "", []
    marks = ",".join("?" * len(INTERNAL_DEVICES))
    return f"AND ({column} IS NULL OR {column} NOT IN ({marks}))", list(INTERNAL_DEVICES)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_answer(row: dict) -> None:
    row = {**row, "sources": json.dumps(row.get("sources", []), ensure_ascii=False),
           "tools": json.dumps(row.get("tools", []), ensure_ascii=False)}
    cols = ", ".join(row)
    marks = ", ".join(f":{k}" for k in row)
    with lock, connect() as conn:
        conn.execute(f"INSERT INTO answers ({cols}) VALUES ({marks})", row)


def log_tool_call(answer_id: str, tool: str, args: dict, ok: bool, latency_ms: int,
                  data_mode: str | None = None, error: str | None = None) -> None:
    with lock, connect() as conn:
        conn.execute(
            "INSERT INTO tool_calls (answer_id, ts, tool, args, ok, latency_ms, data_mode, error) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (answer_id, now_iso(), tool, json.dumps(args, ensure_ascii=False), int(ok), latency_ms, data_mode, error),
        )


def save_feedback(answer_id: str, rating: str, reason: str | None, comment: str | None) -> bool:
    with lock, connect() as conn:
        cur = conn.execute(
            "UPDATE answers SET feedback = ?, feedback_reason = ?, feedback_comment = ? WHERE id = ?",
            (rating, reason, comment, answer_id),
        )
        return cur.rowcount == 1


def save_calibration(key: str, verdicts: dict, comment: str | None) -> None:
    with lock, connect() as conn:
        conn.execute(
            "INSERT INTO calibration (key, verdicts, comment, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET verdicts = excluded.verdicts, comment = excluded.comment, "
            "updated_at = excluded.updated_at",
            (key, json.dumps(verdicts), comment, now_iso()),
        )


def load_calibration() -> dict[str, dict]:
    with lock, connect() as conn:
        rows = conn.execute("SELECT key, verdicts, comment, updated_at FROM calibration").fetchall()
    return {r["key"]: {"verdicts": json.loads(r["verdicts"]), "comment": r["comment"] or "",
                       "updated_at": r["updated_at"]} for r in rows}


def log_trace(answer_id: str, steps: list[dict]) -> None:
    with lock, connect() as conn:
        conn.executemany(
            "INSERT INTO trace_steps (answer_id, seq, step, start_ms, ms, detail, tokens_in, tokens_out) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [(answer_id, i, s["step"], s["start_ms"], s["ms"], s["detail"], s["tokens_in"], s["tokens_out"])
             for i, s in enumerate(steps)],
        )


def load_trace(answer_id: str) -> dict | None:
    """The answer, its trace steps and its tool calls; None if no answer has that id."""
    with lock, connect() as conn:
        answer = conn.execute("SELECT * FROM answers WHERE id = ?", (answer_id,)).fetchone()
        if not answer:
            return None
        steps = [dict(r) for r in conn.execute(
            "SELECT step, start_ms, ms, detail, tokens_in, tokens_out FROM trace_steps WHERE answer_id = ? "
            "ORDER BY seq", (answer_id,))]
        calls = [dict(r) for r in conn.execute(
            "SELECT ts, tool, args, ok, latency_ms, data_mode, error FROM tool_calls WHERE answer_id = ? ORDER BY ts",
            (answer_id,))]
    a = dict(answer)
    for field in ("sources", "tools"):
        a[field] = json.loads(a[field] or "[]")
    return {"answer": a, "steps": steps, "tool_calls": calls}


def recent_answers(limit: int = 30, include_internal: bool = False) -> list[dict]:
    """The latest answers, newest first, for picking one to trace."""
    internal, params = internal_filter(include_internal)
    with lock, connect() as conn:
        rows = conn.execute(
            f"SELECT id, ts, device_id, question, route, guard, latency_ms, error FROM answers WHERE 1 = 1 {internal} "
            "ORDER BY ts DESC LIMIT ?", params + [limit])
        return [dict(r) for r in rows]

