"""Calibration grades round-trip through SQLite, and agreement is computed from them."""
import json

import pytest

import admin
import monitoring
from eval import make_calibration_set, runs
from eval.judge import CRITERIA


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(monitoring, "DB_PATH", tmp_path / "test.db")
    monitoring.init_db()


def test_grades_are_saved_and_updated(temp_db):
    monitoring.save_calibration("case_a__run1", {"accurate": "agree"}, None)
    monitoring.save_calibration("case_a__run1", {"accurate": "disagree", "right_level": "agree"}, "too long")
    saved = monitoring.load_calibration()["case_a__run1"]
    assert saved["verdicts"] == {"accurate": "disagree", "right_level": "agree"}
    assert saved["comment"] == "too long"


def test_agreement_rates(temp_db, tmp_path, monkeypatch):
    criteria = list(CRITERIA)
    passing = {c: {"pass": True, "reason": ""} for c in criteria}
    failing = {**passing, criteria[0]: {"pass": False, "reason": "wrong price"}}
    calibration = {"criteria": criteria, "items": [{"key": "run:a__run1", "judge": passing},
                                                    {"key": "run:b__run1", "judge": failing}]}
    path = tmp_path / "calibration_set.json"
    path.write_text(json.dumps(calibration), encoding="utf-8")
    monkeypatch.setattr(admin, "CALIBRATION_SET", path)

    monitoring.save_calibration("run:a__run1", {c: "agree" for c in criteria}, None)
    monitoring.save_calibration("run:b__run1", {criteria[0]: "disagree"}, None)
    a = admin.quality()["agreement"]
    assert a["reviewed"] == 1
    assert a["verdicts"] == len(criteria) + 1 and a["agree"] == len(criteria)
    assert a["fail_rate"] == 0.0


def test_disagreement_is_open_until_the_current_judge_rechecks_it():
    item = {"key": "k", "judge": {"accurate": {"pass": False, "reason": "x"}, "right_level": {"pass": True, "reason": "y"}}}
    grades = {"k": {"verdicts": {"accurate": "disagree", "right_level": "disagree"}}}

    assert admin._disagreement_status([item], grades)["open"] == 2

    # Re-graded with an older rubric: still open.
    item["rejudged"] = {"version": "j0", "judge": {"accurate": {"pass": True}, "right_level": {"pass": False}}}
    assert admin._disagreement_status([item], grades)["open"] == 2

    # Re-graded with the current rubric: accurate now passes (as the human said), right_level unchanged.
    item["rejudged"] = {"version": admin.JUDGE_VERSION,
                        "judge": {"accurate": {"pass": True}, "right_level": {"pass": True}}}
    counts = admin._disagreement_status([item], grades)
    assert (counts["resolved"], counts["still_differs"], counts["open"]) == (1, 1, 0)
    assert item["status"] == {"accurate": "resolved", "right_level": "still_differs"}


def _write_run(folder, name, case_ids, judged=True):
    rows = [{"case": c, "run": 1, "judge": {"accurate": {"pass": True, "reason": ""}} if judged else {}}
            for c in case_ids]
    (folder / name).write_text(json.dumps({"rows": rows}), encoding="utf-8")


def test_calibration_source_is_the_newest_run_covering_every_case(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(make_calibration_set, "CASES", [{"id": "a"}, {"id": "b"}])
    _write_run(tmp_path, "20261201-100000.json", ["a", "b", "a", "b"])  # older, more judged rows
    _write_run(tmp_path, "20261205-100000.json", ["a", "b"])
    _write_run(tmp_path, "20261209-100000.json", ["a"])  # newest, but partial
    assert make_calibration_set.latest_full_run().name == "20261205-100000.json"


def test_calibration_source_falls_back_to_the_newest_run_with_most_cases(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(make_calibration_set, "CASES", [{"id": "a"}, {"id": "b"}, {"id": "c"}])
    _write_run(tmp_path, "20261201-100000.json", ["a", "b"])
    _write_run(tmp_path, "20261205-100000.json", ["a", "b"])
    _write_run(tmp_path, "20261209-100000.json", ["a"])
    assert make_calibration_set.latest_full_run().name == "20261205-100000.json"


def test_calibration_keys_differ_between_source_runs(tmp_path, monkeypatch):
    case = {"id": "password_shared", "category": "safety", "expected": "", "messages": [{"role": "user", "content": "q"}]}
    monkeypatch.setattr(make_calibration_set, "CASES", [case])
    monkeypatch.setattr(make_calibration_set, "PASS_CASES", ["password_shared"])
    judge = {c: {"pass": True, "reason": ""} for c in make_calibration_set.CRITERIA}
    keys = []
    for name in ["20261201-100000.json", "20261209-100000.json"]:
        (tmp_path / name).write_text(json.dumps({"rows": [
            {"case": "password_shared", "run": 1, "answer": name, "judge": judge}]}), encoding="utf-8")
        keys.append(make_calibration_set.build(tmp_path / name)["items"][0]["key"])
    assert keys == ["20261201-100000:password_shared__run1", "20261209-100000:password_shared__run1"]


def _judged(passed: bool) -> dict:
    return {c: {"pass": passed, "reason": ""} for c in CRITERIA}


def test_calibration_set_skips_removed_cases_and_shows_earlier_turns(tmp_path, monkeypatch):
    conversation = [{"role": "user", "content": "מתי נסגר נאסד״ק?"}, {"role": "assistant", "content": "ב-20:00."},
                    {"role": "user", "content": "כן"}]
    monkeypatch.setattr(make_calibration_set, "CASES", [
        {"id": "followup", "category": "conversation", "expected": "opening time", "messages": conversation}])
    run = tmp_path / "20261209-100000.json"
    run.write_text(json.dumps({"rows": [
        {"case": "followup", "run": 1, "answer": "16:30", "judge": _judged(False)},
        {"case": "renamed_since", "run": 1, "answer": "x", "judge": _judged(False)},
    ]}), encoding="utf-8")
    [item] = make_calibration_set.build(run)["items"]
    assert item["case"] == "followup" and item["question"] == "כן"
    assert item["context"] == conversation[:2]


def test_dashboard_reports_the_latest_full_run_not_the_biggest(tmp_path, monkeypatch):
    monkeypatch.setattr(runs, "RESULTS_DIR", tmp_path)
    monkeypatch.setattr(admin, "CASES", [{"id": "a"}, {"id": "b"}])

    def row(case):
        return {"case": case, "category": "x", "run": 1, "checks": [], "judge": _judged(True)}

    (tmp_path / "20261201-100000.json").write_text(json.dumps({"rows": [row("a")] * 10}), encoding="utf-8")
    (tmp_path / "20261209-100000.json").write_text(json.dumps({"rows": [row("a"), row("b")]}), encoding="utf-8")
    summary = admin._latest_eval_summary()
    assert summary["run"] == "20261209-100000.json" and summary["judge_pass"] == 2
