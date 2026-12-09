"""Admin dashboard metrics, computed from the per-answer and per-tool-call log in SQLite."""
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import review
from config import BASE_DIR, settings
from eval import runs
from eval.cases import CASES
from eval.judge import JUDGE_VERSION, LABELS, RUBRIC_CHANGES
from eval.runs import judge_passed
from monitoring import connect, internal_filter, load_calibration

CALIBRATION_SET = BASE_DIR / "eval" / "calibration_set.json"
# The tools Blinky runs itself (agent.TOOLS without the built-in web_search); listed even with no calls.
FUNCTION_TOOLS = ("get_market_data", "search_blink_site", "convert_time", "set_user_level")

IL = ZoneInfo("Asia/Jerusalem")


def _il_day(ts: str) -> str:
    """Days on the dashboard change at midnight Israel time, not UTC; stored timestamps stay UTC."""
    return datetime.fromisoformat(ts).astimezone(IL).date().isoformat()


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
    internal, internal_params = internal_filter(include_internal)
    params = [since] + internal_params

    with connect() as conn:
        answers = [dict(r) for r in conn.execute(
            f"SELECT * FROM answers WHERE ts >= ? {internal} ORDER BY ts", params)]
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
        # Burn rate over the same unfiltered traffic as `spent`, so evaluation runs count in both.
        window_start = max(datetime.now(timezone.utc) - timedelta(days=3),
                           datetime.fromisoformat(lifetime[3]) if lifetime[3] else datetime.now(timezone.utc))
        window = conn.execute(
            "SELECT COALESCE(SUM(tokens_in),0), COALESCE(SUM(tokens_out),0), COALESCE(SUM(searches),0) "
            "FROM answers WHERE ts >= ?", [window_start.isoformat(timespec="seconds")]).fetchone()

    total = len(answers)
    latencies = [a["latency_ms"] / 1000 for a in answers if a["latency_ms"] is not None]
    errors = [a for a in answers if a["error"]]
    guarded = [a for a in answers if a["guard"] and a["guard"] != "pass"]
    rated = [a for a in answers if a["feedback"]]
    downs = [a for a in rated if a["feedback"] == "down"]
    today = datetime.now(IL).date().isoformat()

    # Daily series: questions, cost, and answers by route.
    by_day: dict[str, dict] = defaultdict(lambda: {"questions": 0, "cost": 0.0, "routes": Counter()})
    for a in answers:
        day = _il_day(a["ts"])
        by_day[day]["questions"] += 1
        by_day[day]["cost"] += _cost(a["tokens_in"] or 0, a["tokens_out"] or 0, a["searches"] or 0)
        by_day[day]["routes"][a["route"] or "unknown"] += 1
    start = (datetime.now(IL) - timedelta(days=days)).date()
    daily = []
    for i in range(days + 1):
        d = (start + timedelta(days=i)).isoformat()
        row = by_day.get(d, {"questions": 0, "cost": 0.0, "routes": Counter()})
        daily.append({"date": d, "questions": row["questions"], "cost": round(row["cost"], 4),
                      "routes": dict(row["routes"])})

    # Budget burn and projected run-out date, from lifetime spend and the recent daily average.
    spent = _cost(lifetime[0], lifetime[1], lifetime[2])
    # Divide by the time that actually passed (at least an hour), so today's partial day doesn't dilute it.
    elapsed_days = max((datetime.now(timezone.utc) - window_start).total_seconds() / 86400, 1 / 24)
    per_day = _cost(*window) / elapsed_days
    remaining = max(settings.budget_usd - spent, 0)
    runout = (datetime.now(IL).date() + timedelta(days=remaining / per_day)).isoformat() \
        if per_day > 0 else None

    routes = Counter(a["route"] or "unknown" for a in answers)
    answered = total - routes.get("error", 0)
    help_file = routes.get("help_file", 0)
    blink_search = routes.get("blink_site_search", 0)

    # Tools: calls, success rate, latency; market data source mix and top tickers.
    # Every tool is listed, also with no calls in the window. web_search runs inside OpenAI's model call,
    # so it has a count (from the answers' tool lists) but no success rate or timing of its own.
    tools: dict[str, dict] = {"web_search": {
        "calls": sum(json.loads(a["tools"] or "[]").count("web_search") for a in answers),
        "ok": None, "p50_ms": None, "p95_ms": None, "hosted": True}}
    for name in sorted(set(FUNCTION_TOOLS) | {c["tool"] for c in calls}):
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
            "questions_today": sum(1 for a in answers if _il_day(a["ts"]) == today),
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
    """Per-case results of the latest full evaluation run (the same run the calibration set uses), if any."""
    found = runs.latest_full_run({c["id"] for c in CASES})
    if not found:
        return None
    path = found[0]
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data["rows"]
    cases: dict[str, dict] = {}
    for r in rows:
        c = cases.setdefault(r["case"], {"case": r["case"], "category": r["category"], "runs": 0,
                                         "code_pass": 0, "judge_pass": 0})
        c["runs"] += 1
        c["code_pass"] += all(ch["pass"] for ch in r["checks"])
        c["judge_pass"] += bool(judge_passed(r.get("judge")))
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
                if criterion not in item["judge"]:  # a renamed or unknown criterion must not break the dashboard
                    continue
                total += 1
                agree += choice == "agree"
                if not item["judge"][criterion]["pass"]:
                    fail_total += 1
                    fail_agree += choice == "agree"
        agreement = {"reviewed": reviewed, "items": len(calibration["items"]), "verdicts": total,
                     "agree": agree, "rate": agree / total if total else None,
                     "fail_rate": fail_agree / fail_total if fail_total else None,
                     **_disagreement_status(calibration["items"], grades)}
    added = review.load_added_cases()
    return {"evaluation": _latest_eval_summary(), "calibration": calibration, "grades": grades,
            "agreement": agreement, "added_cases": added,
            "judge": {"version": JUDGE_VERSION, "changes": RUBRIC_CHANGES, "labels": LABELS}}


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
            if choice != "disagree" or criterion not in item["judge"]:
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
