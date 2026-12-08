"""Re-check calibration disagreements with the current judge rubric.

Applying calibration: when you disagree with the judge on the "Calibrate LLM Judge" tab, the fix goes into the
rubric (CRITERIA / _INSTRUCTIONS in eval/judge.py, with JUDGE_VERSION bumped and a line in RUBRIC_CHANGES) or into
the case's expected answer (eval/cases.py). This script then re-grades only the answers you disagreed on, with the
same saved answer and reference, and stores the new verdicts in eval/calibration_set.json. The tab shows each
disagreement as resolved (the judge now agrees with you) or still open. Costs about one judge call per answer.

Run:  .venv/bin/python -m eval.rejudge_calibration
"""
import json
from datetime import datetime, timezone

from openai import OpenAI

from config import settings
from eval.cases import CASES
from eval.judge import CRITERIA, JUDGE_VERSION, judge
from eval.make_calibration_set import OUT
from monitoring import load_calibration


def main() -> None:
    data = json.loads(OUT.read_text(encoding="utf-8"))
    grades = load_calibration()
    by_id = {c["id"]: c for c in CASES}
    client = OpenAI(api_key=settings.openai_api_key)
    done = 0
    for item in data["items"]:
        verdicts = grades.get(item["key"], {}).get("verdicts", {})
        if "disagree" not in verdicts.values():
            continue
        if item.get("rejudged", {}).get("version") == JUDGE_VERSION:
            continue  # already checked with this rubric
        case = by_id.get(item["case"]) or {"messages": [{"role": "user", "content": item["question"]}],
                                           "expected": item["expected"]}
        verdict, _usage = judge(client, case, item["answer"], item.get("market", []), item.get("level", "beginner"))
        item["rejudged"] = {"version": JUDGE_VERSION, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "judge": {c: {"pass": verdict[c]["pass"], "reason": verdict[c]["reason"]} for c in CRITERIA}}
        done += 1
        print(f"re-graded {item['key']}")
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{done} answers re-graded with judge {JUDGE_VERSION}")


if __name__ == "__main__":
    main()
