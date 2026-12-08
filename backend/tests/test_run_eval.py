"""run_eval saves what finished: a run that raises becomes a failed row, and Ctrl-C saves a partial file."""
import json
import sys

import pytest

from eval import run_eval

CASES = [{"id": "a", "category": "x"}, {"id": "b", "category": "x"}, {"id": "c", "category": "x"}]


def _row(case, run):
    return {"case": case["id"], "category": case["category"], "run": run, "answer": "ok", "route": "general",
            "level": "beginner", "tools": [], "guard": "pass", "error": None, "answer_id": None,
            "tokens": {"in": 1, "out": 1}, "judge_tokens": {"in": 0, "out": 0}, "latency_s": 1.0,
            "checks": [{"check": "no_error", "pass": True, "detail": ""}], "judge": {}, "market": []}


@pytest.fixture
def results(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(run_eval, "CASES", CASES)
    monkeypatch.setattr(sys, "argv", ["run_eval", "--runs", "1", "--no-judge", "--workers", "1"])
    return tmp_path


def _saved(folder):
    [path] = folder.glob("*.json")
    return json.loads(path.read_text(encoding="utf-8"))


def test_a_run_that_raises_is_saved_as_a_failed_row(results, monkeypatch):
    def run_case(case, run, use_judge):
        if case["id"] == "b":
            raise KeyError("unknown check")
        return _row(case, run)

    monkeypatch.setattr(run_eval, "run_case", run_case)
    run_eval.main()
    data = _saved(results)
    assert [r["case"] for r in data["rows"]] == ["a", "b", "c"]
    assert data["rows"][1]["checks"][0]["check"] == "run" and "KeyError" in data["rows"][1]["error"]
    assert data["partial"] is False


def test_ctrl_c_saves_the_finished_runs_as_partial(results, monkeypatch):
    def run_case(case, run, use_judge):
        if case["id"] == "c":
            raise KeyboardInterrupt
        return _row(case, run)

    monkeypatch.setattr(run_eval, "run_case", run_case)
    run_eval.main()
    data = _saved(results)
    assert [r["case"] for r in data["rows"]] == ["a", "b"]
    assert data["partial"] is True
    assert "partial: 2 of 3 runs" in (results / "latest.md").read_text(encoding="utf-8")


def test_judge_errors_are_reported_not_hidden():
    judged = {c: {"pass": True, "reason": ""} for c in run_eval.CRITERIA}
    failed = {**judged, "accurate": {"pass": False, "reason": "wrong price"}}
    case = CASES[0]
    rows = [{**_row(case, 1), "judge": judged}, {**_row(case, 2), "judge": failed},
            {**_row(case, 3), "judge": {"_error": "APITimeoutError: timed out"}}]
    report = run_eval.summarize(rows, [case], use_judge=True)
    assert "1/2 runs passed every criterion; **1 not judged**" in report
    assert "- judge error: APITimeoutError: timed out" in report
