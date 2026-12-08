"""Admin dashboard metrics, computed from the per-answer and per-tool-call log in SQLite."""
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from config import BASE_DIR, settings
from eval.judge import JUDGE_VERSION, RUBRIC_CHANGES
from monitoring import _connect, load_calibration

CALIBRATION_SET = BASE_DIR / "eval" / "calibration_set.json"
RESULTS_DIR = BASE_DIR / "eval" / "results"

# Traffic from the evaluation runner and test scripts, hidden unless asked for.
INTERNAL_DEVICES = ("eval", "bugfix-test")


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(pct / 100 * (len(ordered) - 1))))]


def _cost(tokens_in: int, tokens_out: int, searches: int) -> float:
    return (tokens_in * settings.price_input_per_m + tokens_out * settings.price_output_per_m) / 1_000_000 \
        + searches * settings.price_per_search


def stats(days: int = 7, include_internal: bool = False) -> dict:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    internal_filter = "" if include_internal else \
        f"AND (device_id IS NULL OR device_id NOT IN ({','.join('?' * len(INTERNAL_DEVICES))}))"
    params = [since] + ([] if include_internal else list(INTERNAL_DEVICES))

    with _connect() as conn:
        answers = [dict(r) for r in conn.execute(
            f"SELECT * FROM answers WHERE ts >= ? {internal_filter} ORDER BY ts", params)]
        ids = [a["id"] for a in answers]
        calls = []
        if ids:
            marks = ",".join("?" * len(ids))
            calls = [dict(r) for r in conn.execute(
                f"SELECT * FROM tool_calls WHERE answer_id IN ({marks}) ORDER BY ts", ids)]
        # Budget counts every call ever made with the key, including evaluation runs.
        lifetime = conn.execute(
            "SELECT COALESCE(SUM(tokens_in),0), COALESCE(SUM(tokens_out),0), COALESCE(SUM(searches),0), "
            "MIN(ts) FROM answers").fetchone()

    total = len(answers)
    latencies = [a["latency_ms"] / 1000 for a in answers if a["latency_ms"] is not None]
    errors = [a for a in answers if a["error"]]
    guarded = [a for a in answers if a["guard"] and a["guard"] != "pass"]
    rated = [a for a in answers if a["feedback"]]
    downs = [a for a in rated if a["feedback"] == "down"]
    today = datetime.now(timezone.utc).date().isoformat()

    # Daily series: questions, cost, and answers by route.
    by_day: dict[str, dict] = defaultdict(lambda: {"questions": 0, "cost": 0.0, "routes": Counter()})
    for a in answers:
        day = a["ts"][:10]
        by_day[day]["questions"] += 1
        by_day[day]["cost"] += _cost(a["tokens_in"] or 0, a["tokens_out"] or 0, a["searches"] or 0)
        by_day[day]["routes"][a["route"] or "unknown"] += 1
    start = date.fromisoformat(since[:10])
    daily = []
    for i in range(days + 1):
        d = (start + timedelta(days=i)).isoformat()
        row = by_day.get(d, {"questions": 0, "cost": 0.0, "routes": Counter()})
        daily.append({"date": d, "questions": row["questions"], "cost": round(row["cost"], 4),
                      "routes": dict(row["routes"])})

    # Budget burn and projected run-out date, from lifetime spend and the recent daily average.
    spent = _cost(lifetime[0], lifetime[1], lifetime[2])
    recent = [d["cost"] for d in daily[-3:]]
    per_day = sum(recent) / len(recent) if recent else 0
    remaining = max(settings.budget_usd - spent, 0)
    runout = (datetime.now(timezone.utc).date() + timedelta(days=remaining / per_day)).isoformat() \
        if per_day > 0 else None

    routes = Counter(a["route"] or "unknown" for a in answers)
    answered = total - routes.get("error", 0)
    help_file = routes.get("help_file", 0)
    blink_search = routes.get("blink_site_search", 0)

    # Tools: calls, success rate, latency; market data source mix and top tickers.
    tools: dict[str, dict] = {}
    for name in sorted({c["tool"] for c in calls}):
        mine = [c for c in calls if c["tool"] == name]
        lat = [c["latency_ms"] for c in mine if c["latency_ms"] is not None]
        tools[name] = {"calls": len(mine), "ok": sum(c["ok"] for c in mine),
                       "p50_ms": _percentile(lat, 50), "p95_ms": _percentile(lat, 95)}
    market_calls = [c for c in calls if c["tool"] == "get_market_data"]
    market_modes = Counter(c["data_mode"] or "failed" for c in market_calls)
    tickers = Counter()
    unsupported = Counter()
    for c in market_calls:
        symbol = (json.loads(c["args"] or "{}").get("symbol") or "?").upper()
        (tickers if c["ok"] else unsupported)[symbol] += 1
    hits = market_modes.get("cache", 0)
    fetches = hits + market_modes.get("live", 0)

    # Help-file gaps: questions that needed a search of Blink's site.
    gaps = Counter(a["question"].strip() for a in answers if a["route"] == "blink_site_search")

    def brief(a: dict) -> dict:
        return {"id": a["id"], "ts": a["ts"], "question": a["question"], "answer": (a["answer"] or "")[:400],
                "route": a["route"], "guard": a["guard"], "error": a["error"], "level": a["level"],
                "prompt_version": a["prompt_version"], "feedback_reason": a["feedback_reason"],
                "feedback_comment": a["feedback_comment"]}

    tool_errors = [{"ts": c["ts"], "tool": c["tool"], "args": c["args"], "error": c["error"]}
                   for c in calls if not c["ok"]]

    return {
        "window_days": days,
        "include_internal": include_internal,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overview": {
            "questions": total,
            "questions_today": sum(1 for a in answers if a["ts"].startswith(today)),
            "devices": len({a["device_id"] for a in answers if a["device_id"]}),
            "latency_p50_s": _percentile(latencies, 50),
            "latency_p95_s": _percentile(latencies, 95),
            "error_rate": len(errors) / total if total else 0,
            "guard_rate": len(guarded) / total if total else 0,
            "thumbs_down_rate": len(downs) / len(rated) if rated else None,
            "rated": len(rated),
        },
        "budget": {
            "budget_usd": settings.budget_usd,
            "spent_usd": round(spent, 3),
            "since": lifetime[3],
            "per_day_usd": round(per_day, 3),
            "projected_runout": runout,
            "rates": {"input_per_m": settings.price_input_per_m, "output_per_m": settings.price_output_per_m,
                      "per_search": settings.price_per_search},
        },
        "daily": daily,
        "routes": dict(routes),
        "help_coverage": help_file / (help_file + blink_search) if help_file + blink_search else None,
        "help_gaps": [{"question": q, "count": n} for q, n in gaps.most_common(15)],
        "tools": tools,
        "market": {
            "modes": dict(market_modes),
            "cache_hit_ratio": hits / fetches if fetches else None,
            "top_tickers": [{"symbol": s, "count": n} for s, n in tickers.most_common(10)],
            "unsupported": [{"symbol": s, "count": n} for s, n in unsupported.most_common(10)],
        },
        "guard_events": Counter(a["guard"].split(":")[0] + ": " + a["guard"].split(":", 1)[1].strip()[:60]
                                for a in guarded if ":" in a["guard"]).most_common(10),
        "errors": [brief(a) for a in reversed(errors)][:20],
        "tool_errors": list(reversed(tool_errors))[:20],
        "feedback": {
            "up": sum(1 for a in rated if a["feedback"] == "up"),
            "down": len(downs),
            "reasons": dict(Counter(a["feedback_reason"] or "no reason" for a in downs)),
            "queue": [brief(a) for a in reversed(downs)][:30],
        },
    }


def _latest_eval_summary() -> dict | None:
    """Per-case results of the most recent full evaluation run, if one exists locally."""
    runs = sorted(RESULTS_DIR.glob("*.json"))
    best = None
    for path in runs:
        data = json.loads(path.read_text(encoding="utf-8"))
        if best is None or len(data.get("rows", [])) >= len(best[1].get("rows", [])):
            best = (path, data)
    if not best:
        return None
    path, data = best
    rows = data["rows"]
    cases: dict[str, dict] = {}
    for r in rows:
        c = cases.setdefault(r["case"], {"case": r["case"], "category": r["category"], "runs": 0,
                                         "code_pass": 0, "judge_pass": 0})
        c["runs"] += 1
        c["code_pass"] += all(ch["pass"] for ch in r["checks"])
        judge = r.get("judge") or {}
        c["judge_pass"] += bool(judge) and "_error" not in judge and all(v["pass"] for k, v in judge.items())
    return {"run": path.name, "prompt_version": data.get("prompt_version"), "model": data.get("model"),
            "judge_model": data.get("judge_model"), "runs": len(rows),
            "code_pass": sum(c["code_pass"] for c in cases.values()),
            "judge_pass": sum(c["judge_pass"] for c in cases.values()),
            "cases": list(cases.values())}


def quality() -> dict:
    calibration = json.loads(CALIBRATION_SET.read_text(encoding="utf-8")) if CALIBRATION_SET.exists() else None
    grades = load_calibration()
    agreement = None
    if calibration:
        total = agree = fail_total = fail_agree = reviewed = 0
        for item in calibration["items"]:
            verdicts = grades.get(item["key"], {}).get("verdicts", {})
            if len(verdicts) == len(calibration["criteria"]):
                reviewed += 1
            for criterion, choice in verdicts.items():
                total += 1
                agree += choice == "agree"
                if not item["judge"][criterion]["pass"]:
                    fail_total += 1
                    fail_agree += choice == "agree"
        agreement = {"reviewed": reviewed, "items": len(calibration["items"]), "verdicts": total,
                     "agree": agree, "rate": agree / total if total else None,
                     "fail_rate": fail_agree / fail_total if fail_total else None,
                     **_disagreement_status(calibration["items"], grades)}
    added = json.loads((BASE_DIR / "eval" / "added_cases.json").read_text(encoding="utf-8")) \
        if (BASE_DIR / "eval" / "added_cases.json").exists() else []
    return {"evaluation": _latest_eval_summary(), "calibration": calibration, "grades": grades,
            "agreement": agreement, "added_cases": added,
            "judge": {"version": JUDGE_VERSION, "changes": RUBRIC_CHANGES}}


def _disagreement_status(items: list[dict], grades: dict) -> dict:
    """Per disagreement: is it fixed in the current judge? Sets item["status"][criterion] and returns totals.

    resolved: re-graded with the current rubric and the judge now gives the verdict the human expected.
    still_differs: re-graded with the current rubric, same verdict as before.
    open: not re-graded since the disagreement, or the rubric changed since then.
    """
    counts = {"disagreements": 0, "resolved": 0, "still_differs": 0, "open": 0}
    for item in items:
        rejudged = item.get("rejudged") if item.get("rejudged", {}).get("version") == JUDGE_VERSION else None
        item["status"] = {}
        for criterion, choice in grades.get(item["key"], {}).get("verdicts", {}).items():
            if choice != "disagree":
                continue
            expected_pass = not item["judge"][criterion]["pass"]
            if rejudged is None:
                status = "open"
            elif rejudged["judge"][criterion]["pass"] == expected_pass:
                status = "resolved"
            else:
                status = "still_differs"
            item["status"][criterion] = status
            counts["disagreements"] += 1
            counts[status] += 1
    return counts
