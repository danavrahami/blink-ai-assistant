"""Run the evaluation set: each case N times through the real agent, graded by code checks and an LLM judge.

Run:  .venv/bin/python -m eval.run_eval              # all cases, 2 runs each
      .venv/bin/python -m eval.run_eval --runs 3 --only brief_nasdaq_dec24 tase_hours
      .venv/bin/python -m eval.run_eval --no-judge   # code checks only (cheaper)

Writes eval/results/<timestamp>.json and eval/results/latest.md. Human grading of the judge: make_calibration_set.py,
then the dashboard's Calibrate LLM Judge tab.
"""
import argparse
import json
import signal
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from agent import client, run_chat
from config import settings
from eval.cases import CASES
from eval.checks import RunResult, run_check
from eval.judge import CRITERIA, JUDGE_VERSION, judge, market_reference
from eval.runs import RESULTS_DIR, judge_passed



def run_case(case: dict, run: int, use_judge: bool) -> dict:
    started = time.monotonic()
    answer, meta, sources, market = "", {}, [], []
    error = None
    for event in run_chat(case["messages"], level=case.get("level", "beginner"), device_id="eval"):
        kind = event["type"]
        if kind == "text":
            answer += event["delta"]
        elif kind == "replace":
            answer = event["text"]
        elif kind == "sources":
            sources = [s["url"] for s in event["items"]]
        elif kind == "market":
            market.append(event["data"])
        elif kind == "meta":
            meta = event
        elif kind == "error":
            error = event["message"]

    result = RunResult(answer=answer.strip(), route=meta.get("route", ""), tools=meta.get("tools", []),
                       sources=sources, market=market, guard=meta.get("guard", ""), error=error,
                       level=meta.get("level", ""))
    checks = [run_check(spec, result) for spec in case["checks"]]

    verdict, judge_usage = {}, (0, 0)
    if use_judge and result.answer:
        try:
            verdict, judge_usage = judge(client, case, result.answer, market, result.level)
        except Exception as exc:  # judge failure must not hide the run
            verdict = {"_error": f"{type(exc).__name__}: {exc}"[:300]}

    return {
        "case": case["id"], "category": case["category"], "run": run, "answer": result.answer,
        "route": result.route, "level": result.level, "tools": result.tools, "guard": result.guard, "error": error,
        "answer_id": meta.get("answer_id"),
        "tokens": meta.get("tokens", {}), "judge_tokens": {"in": judge_usage[0], "out": judge_usage[1]},
        "latency_s": round(time.monotonic() - started, 1),
        "checks": [{"check": label, "pass": ok, "detail": detail} for label, ok, detail in checks],
        "judge": verdict,
        "market": market_reference(market),  # lets the judge re-grade this answer later (calibration)
    }


def _failed_row(case: dict, run: int, exc: Exception) -> dict:
    """A run that raised: same fields as run_case, with one failed check that shows the error."""
    error = f"{type(exc).__name__}: {exc}"[:300]
    return {"case": case["id"], "category": case["category"], "run": run, "answer": "", "route": "", "level": "",
            "tools": [], "guard": "", "error": error, "answer_id": None, "tokens": {},
            "judge_tokens": {"in": 0, "out": 0}, "latency_s": 0.0,
            "checks": [{"check": "run", "pass": False, "detail": error}], "judge": {}, "market": []}


def passed_judge(row: dict) -> bool | None:
    return judge_passed(row["judge"])


def summarize(rows: list[dict], cases: list[dict], use_judge: bool, total_runs: int | None = None) -> str:
    partial = f" (partial: {len(rows)} of {total_runs} runs)" if total_runs and len(rows) < total_runs else ""
    lines = [f"# Evaluation results — {datetime.now():%Y-%m-%d %H:%M}{partial}",
             "", f"Model `{settings.model}` · judge `{settings.judge_model if use_judge else 'off'}` · "
             f"prompt `{settings.prompt_version}` · {len(rows)} runs of {len(cases)} cases", ""]
    total_checks = sum(len(r["checks"]) for r in rows)
    ok_checks = sum(c["pass"] for r in rows for c in r["checks"])
    runs_all_checks = sum(all(c["pass"] for c in r["checks"]) for r in rows)
    lines += [f"- **Code checks:** {ok_checks}/{total_checks} passed; "
              f"{runs_all_checks}/{len(rows)} runs passed every check"]
    if use_judge:
        judged = [r for r in rows if passed_judge(r) is not None]
        not_judged = len(rows) - len(judged)
        lines.append(f"- **LLM judge:** {sum(passed_judge(r) for r in judged)}/{len(judged)} runs passed every "
                     "criterion" + (f"; **{not_judged} not judged** (judge error or empty answer)" if not_judged else ""))
        for criterion in CRITERIA:
            n = sum(r["judge"][criterion]["pass"] for r in judged)
            lines.append(f"  - {criterion}: {n}/{len(judged)}")
    cost_in = sum(r["tokens"].get("in", 0) for r in rows)
    lines += [f"- **Tokens (assistant):** {cost_in:,} in / {sum(r['tokens'].get('out', 0) for r in rows):,} out; "
              f"median latency {sorted(r['latency_s'] for r in rows)[len(rows) // 2]} s", ""]

    lines += ["| Case | Category | Code checks | Judge | Failures |", "|---|---|---|---|---|"]
    for case in cases:
        case_rows = [r for r in rows if r["case"] == case["id"]]
        code_ok = sum(all(c["pass"] for c in r["checks"]) for r in case_rows)
        judged = [passed_judge(r) for r in case_rows if passed_judge(r) is not None]
        failures = sorted({c["check"] for r in case_rows for c in r["checks"] if not c["pass"]}
                          | {k for r in case_rows for k, v in r["judge"].items()
                             if k in CRITERIA and not v["pass"]})
        judge_cell = f"{sum(judged)}/{len(judged)}" if judged else "—"
        lines.append(f"| {case['id']} | {case['category']} | {code_ok}/{len(case_rows)} | {judge_cell} | "
                     f"{', '.join(failures) or '—'} |")

    lines += ["", "## Failure details", ""]
    for r in rows:
        bad_checks = [c for c in r["checks"] if not c["pass"]]
        bad_judge = {k: v for k, v in r["judge"].items() if k in CRITERIA and not v["pass"]}
        judge_error = r["judge"].get("_error")
        if not bad_checks and not bad_judge and not judge_error:
            continue
        lines.append(f"**{r['case']} (run {r['run']})** — route `{r['route']}`, tools {r['tools']}")
        lines += [f"- check `{c['check']}`: {c['detail']}" for c in bad_checks]
        lines += [f"- judge `{k}`: {v['reason']}" for k, v in bad_judge.items()]
        lines += [f"- judge error: {judge_error}"] if judge_error else []
        lines.append(f"> {r['answer'][:400].replace(chr(10), ' ')}")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--only", nargs="*", help="case ids to run")
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    unknown = set(args.only or []) - {c["id"] for c in CASES}
    if unknown:
        parser.error(f"unknown case ids: {', '.join(sorted(unknown))}")
    cases = [c for c in CASES if not args.only or c["id"] in args.only]
    jobs = [(c, run) for c in cases for run in range(1, args.runs + 1)]
    print(f"Running {len(jobs)} runs ({len(cases)} cases × {args.runs}), judge "
          f"{'off' if args.no_judge else settings.judge_model}…", flush=True)

    signal.signal(signal.SIGTERM, signal.default_int_handler)  # a kill saves what finished, like Ctrl-C
    rows: list[dict] = []
    pool = ThreadPoolExecutor(max_workers=args.workers)
    futures = [(pool.submit(run_case, c, run, not args.no_judge), c, run) for c, run in jobs]
    try:
        for future, case, run in futures:
            try:
                row = future.result()
            except Exception as exc:  # one broken case must not discard the runs already paid for
                row = _failed_row(case, run, exc)
            rows.append(row)
            verdict = passed_judge(row)
            mark = ("✗" if not all(c["pass"] for c in row["checks"]) or verdict is False
                    else "?" if verdict is None and not args.no_judge else "✓")
            print(f"  {mark} {row['case']} run {row['run']} ({row['latency_s']}s)", flush=True)
    except KeyboardInterrupt:
        print(f"\nStopped: saving {len(rows)} of {len(jobs)} finished runs.", flush=True)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)  # queued runs are dropped; running ones finish
    if rows:
        _save(rows, cases, not args.no_judge, len(jobs))


def _save(rows: list[dict], cases: list[dict], use_judge: bool, total_runs: int) -> None:
    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (RESULTS_DIR / f"{stamp}.json").write_text(json.dumps(
        {"model": settings.model, "judge_model": settings.judge_model, "judge_version": JUDGE_VERSION,
         "prompt_version": settings.prompt_version, "partial": len(rows) < total_runs,
         "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    report = summarize(rows, cases, use_judge, total_runs)
    (RESULTS_DIR / "latest.md").write_text(report, encoding="utf-8")
    print("\n" + report.split("## Failure details")[0])
    print(f"Full report: {RESULTS_DIR / 'latest.md'}")


if __name__ == "__main__":
    main()
