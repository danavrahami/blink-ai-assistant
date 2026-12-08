"""Saved evaluation runs: where they live, which one to report on, and whether the judge passed an answer."""
import json
from pathlib import Path

from eval.judge import CRITERIA

RESULTS_DIR = Path(__file__).resolve().parent / "results"


def judge_passed(verdict: dict) -> bool | None:
    """True or False for a judged answer; None when the judge didn't run or failed."""
    if not verdict or "_error" in verdict:
        return None
    return all(verdict[c]["pass"] for c in CRITERIA)


def latest_full_run(case_ids: set[str], results_dir: Path | None = None) -> tuple[Path, int] | None:
    """The newest run covering every case in `case_ids`; if none does yet, the newest run with the most of them.

    Returns the run's path and how many of the cases it covers, or None when there are no saved runs.
    """
    runs = []  # (cases covered, file name, path); file names are timestamps, so later sorts newer
    for path in (results_dir or RESULTS_DIR).glob("*.json"):
        rows = json.loads(path.read_text(encoding="utf-8")).get("rows", [])
        runs.append((len({r["case"] for r in rows} & case_ids), path.name, path))
    if not runs:
        return None
    full = [r for r in runs if r[0] == len(case_ids)]
    covered, _, path = max(full, key=lambda r: r[1]) if full else max(runs)
    return path, covered
