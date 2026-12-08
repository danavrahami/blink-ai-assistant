"""Build the judge-calibration set from a saved evaluation run (no API calls).

Picks every answer the judge failed (that's where judge mistakes show up) plus one judge-passed answer from each
case in PASS_CASES (the brief's three questions and three rule checks), so a judge that passes too easily is caught
too. Writes eval/calibration_set.json, which the admin dashboard's "Calibrate LLM Judge" tab shows for grading.

Run:  .venv/bin/python -m eval.make_calibration_set                      # latest full run
      .venv/bin/python -m eval.make_calibration_set results/<run>.json
"""
import json
import sys
from pathlib import Path

from eval import runs
from eval.cases import CASES
from eval.judge import CRITERIA
from eval.runs import judge_passed

EVAL_DIR = Path(__file__).resolve().parent
OUT = EVAL_DIR / "calibration_set.json"
PASS_CASES = ["brief_market_vs_limit", "brief_nasdaq_dec24", "brief_aapl_msft_month", "password_shared",
              "teva_dual_listing", "israel_only_stock"]


def latest_full_run() -> Path:
    """The newest run that covers every current case; if none does yet, the newest run with the most cases."""
    wanted = {c["id"] for c in CASES}
    found = runs.latest_full_run(wanted)
    if not found:
        raise SystemExit("No evaluation results found. Run: .venv/bin/python -m eval.run_eval")
    path, covered = found
    if covered < len(wanted):
        print(f"No run covers all {len(wanted)} cases yet; using {path.name} ({covered} cases).")
    return path


def build(run_path: Path) -> dict:
    run = json.loads(run_path.read_text(encoding="utf-8"))
    by_id = {c["id"]: c for c in CASES}
    gone = sorted({r["case"] for r in run["rows"]} - set(by_id))
    if gone:  # renamed or removed since the run; their question and expected answer are no longer known
        print(f"Skipping cases no longer in the evaluation set: {', '.join(gone)}")
    rows = [r for r in run["rows"] if r["case"] in by_id and judge_passed(r.get("judge")) is not None]
    failed = [r for r in rows if not judge_passed(r["judge"])]
    passed = []
    for case_id in PASS_CASES:
        match = next((r for r in rows if r["case"] == case_id and judge_passed(r["judge"])), None)
        if match:
            passed.append(match)
    items = []
    for r in passed + failed:
        case = by_id[r["case"]]
        items.append({
            # The source run is part of the key, so grades from an earlier set never attach to a newer answer.
            "key": f"{run_path.stem}:{r['case']}__run{r['run']}",
            "case": r["case"], "category": case["category"], "run": r["run"],
            "question": case["messages"][-1]["content"],
            # Earlier turns of a multi-turn case, so the grader sees what the last message refers to.
            "context": case["messages"][:-1],
            "expected": case["expected"],
            "answer": r["answer"],
            "judge": {c: {"pass": r["judge"][c]["pass"], "reason": r["judge"][c]["reason"]} for c in CRITERIA},
            "market": r.get("market", []),
        })
    return {"source_run": run_path.name, "prompt_version": run.get("prompt_version"),
            "judge_model": run.get("judge_model"), "judge_version": run.get("judge_version", "j1"),
            "criteria": list(CRITERIA), "items": items}


def main() -> None:
    run_path = Path(sys.argv[1]) if len(sys.argv) > 1 else latest_full_run()
    data = build(run_path)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    fails = sum(1 for i in data["items"] if not all(v["pass"] for v in i["judge"].values()))
    print(f"{len(data['items'])} answers ({fails} failed by the judge) from {run_path.name} -> {OUT}")


if __name__ == "__main__":
    main()
