"""Calibration grades round-trip through SQLite, and agreement is computed from them."""
import pytest

import admin
import monitoring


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


def test_agreement_rates(temp_db):
    data = admin.quality()
    assert data["calibration"]["items"], "calibration_set.json should be committed"
    item = data["calibration"]["items"][0]
    failed = next(i for i in data["calibration"]["items"] if not all(v["pass"] for v in i["judge"].values()))
    failed_criterion = next(c for c, v in failed["judge"].items() if not v["pass"])
    monitoring.save_calibration(item["key"], {c: "agree" for c in data["calibration"]["criteria"]}, None)
    monitoring.save_calibration(failed["key"], {failed_criterion: "disagree"}, None)
    a = admin.quality()["agreement"]
    assert a["reviewed"] == 1
    assert a["verdicts"] == 6 and a["agree"] == 5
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
