"""Review queue: findings from real usage (👎, help-file gaps, errors), their triage, and new evaluation cases.

Every finding gets a decision (status + note). A finding worth keeping as a regression test is added to
eval/added_cases.json, which the evaluation runner loads alongside eval/cases.py.
"""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from admin import INTERNAL_DEVICES
from config import BASE_DIR
from monitoring import _connect, _lock, now_iso

ADDED_CASES = BASE_DIR / "eval" / "added_cases.json"
STATUSES = {
    "open": "Open",
    "fixed": "Fixed",
    "content": "Content team",
    "wont_fix": "Not a bug",  # key kept so decisions already saved keep their status
    "test": "Test traffic",
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS triage (
    finding_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT,
    updated_at TEXT NOT NULL
);
"""


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.executescript(_SCHEMA)


def _gap_id(question: str) -> str:
    return "gap:" + hashlib.sha1(question.strip().encode("utf-8")).hexdigest()[:12]


def load_added_cases() -> list[dict]:
    if not ADDED_CASES.exists():
        return []
    return json.loads(ADDED_CASES.read_text(encoding="utf-8"))


def add_eval_case(finding_id: str, question: str, expected: str, category: str) -> dict:
    cases = load_added_cases()
    existing = next((c for c in cases if c["source"] == finding_id), None)
    case = {
        "id": existing["id"] if existing else f"review_{len(cases) + 1:03d}",
        "category": f"from review: {category}",
        "messages": [{"role": "user", "content": question.strip()}],
        "checks": [],
        "expected": expected.strip(),
        "source": finding_id,
        "added_at": now_iso(),
    }
    cases = [c for c in cases if c["source"] != finding_id] + [case]
    ADDED_CASES.write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    return case


def save_triage(finding_id: str, kind: str, status: str, note: str | None) -> None:
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status}")
    with _lock, _connect() as conn:
        conn.execute(
            "INSERT INTO triage (finding_id, kind, status, note, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(finding_id) DO UPDATE SET status = excluded.status, note = excluded.note, "
            "updated_at = excluded.updated_at",
            (finding_id, kind, status, note, now_iso()),
        )


def findings(days: int = 30, include_internal: bool = False) -> dict:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    internal = "" if include_internal else \
        f"AND (a.device_id IS NULL OR a.device_id NOT IN ({','.join('?' * len(INTERNAL_DEVICES))}))"
    params = [since] + ([] if include_internal else list(INTERNAL_DEVICES))

    with _lock, _connect() as conn:
        answers = [dict(r) for r in conn.execute(
            f"SELECT a.* FROM answers a WHERE a.ts >= ? {internal} ORDER BY a.ts DESC", params)]
        tool_errors = [dict(r) for r in conn.execute(
            f"SELECT t.*, a.question, a.answer, a.prompt_version, a.device_id FROM tool_calls t JOIN answers a "
            f"ON a.id = t.answer_id WHERE t.ok = 0 AND t.ts >= ? {internal} ORDER BY t.ts DESC", params)]
        triage = {r["finding_id"]: dict(r) for r in conn.execute("SELECT * FROM triage")}

    added = {c["source"]: c["id"] for c in load_added_cases()}
    items: list[dict] = []

    def add(finding_id: str, kind: str, **fields) -> None:
        t = triage.get(finding_id, {})
        items.append({"id": finding_id, "kind": kind, "status": t.get("status", "open"), "note": t.get("note") or "",
                      "eval_case": added.get(finding_id), **fields})

    for a in answers:
        if a["feedback"] == "down":
            add(f"answer:{a['id']}", "thumbs_down", ts=a["ts"], question=a["question"], answer=a["answer"],
                route=a["route"], prompt_version=a["prompt_version"],
                detail=a["feedback_reason"] or "no reason", comment=a["feedback_comment"])
        if a["error"]:
            add(f"error:{a['id']}", "error", ts=a["ts"], question=a["question"], answer=a["answer"],
                route=a["route"], prompt_version=a["prompt_version"], detail=a["error"])

    gaps: dict[str, dict] = {}
    for a in answers:
        if a["route"] == "blink_site_search":
            g = gaps.setdefault(a["question"].strip(), {"count": 0, "ts": a["ts"], "answer": a["answer"],
                                                      "prompt_version": a["prompt_version"]})
            g["count"] += 1
    for question, g in gaps.items():
        add(_gap_id(question), "help_gap", ts=g["ts"], question=question, answer=g["answer"],
            route="blink_site_search", prompt_version=g["prompt_version"], detail=f"asked {g['count']}×")

    for t in tool_errors:
        add(f"tool:{t['id']}", "tool_error", ts=t["ts"], question=t["question"], answer=t["answer"] or "",
            route=t["tool"], prompt_version=t["prompt_version"], detail=f"{t['error']} · {t['args']}")

    items.sort(key=lambda i: i["ts"], reverse=True)
    counts = {s: sum(1 for i in items if i["status"] == s) for s in STATUSES}
    return {"window_days": days, "include_internal": include_internal, "statuses": STATUSES,
            "counts": counts, "items": items, "added_cases": load_added_cases()}


def open_count(days: int = 30, include_internal: bool = False) -> int:
    return findings(days, include_internal)["counts"]["open"]


init_db()
