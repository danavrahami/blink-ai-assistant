"""Review queue: findings from the log, triage decisions, and cases added to the evaluation set."""
import json

import pytest

import monitoring
import review


@pytest.fixture
def temp_store(tmp_path, monkeypatch):
    monkeypatch.setattr(monitoring, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(review, "ADDED_CASES", tmp_path / "added_cases.json")
    monitoring.init_db()


def log(answer_id, **fields):
    row = {"id": answer_id, "ts": monitoring.now_iso(), "device_id": "phone", "model": "m", "prompt_version": "v8",
           "route": "general", "level": "beginner", "question": "q", "answer": "a", "sources": [], "tools": [],
           "guard": "pass", "tokens_in": 1, "tokens_out": 1, "searches": 0, "latency_ms": 1, "error": None}
    monitoring.log_answer({**row, **fields})


def test_findings_collect_thumbs_down_gaps_errors_and_tool_errors(temp_store):
    log("a1")
    monitoring.save_feedback("a1", "down", "לא ברור", None)
    log("a2", route="blink_site_search", question="איך מחליפים טלפון?")
    log("a3", route="blink_site_search", question="איך מחליפים טלפון?")
    log("a4", route="error", error="Timeout")
    log("a5", route="market_data", answer="SNP isn't a US ticker; the S&P 500 is tracked by SPY.")
    monitoring.log_tool_call("a5", "get_market_data", {"symbol": "SNP"}, False, 10, None, "not_found")
    log("a6", device_id="eval", route="error", error="hidden")  # evaluation traffic is hidden by default

    data = review.findings()
    kinds = sorted(i["kind"] for i in data["items"])
    assert kinds == ["error", "help_gap", "thumbs_down", "tool_error"]
    gap = next(i for i in data["items"] if i["kind"] == "help_gap")
    assert gap["detail"] == "asked 2×"
    tool = next(i for i in data["items"] if i["kind"] == "tool_error")
    assert tool["answer"].startswith("SNP isn't a US ticker")  # the reviewer sees what the user got
    assert data["counts"]["open"] == 4
    assert len(review.findings(include_internal=True)["items"]) == 5


def test_triage_status_and_note_are_saved(temp_store):
    log("a1", route="error", error="Timeout")
    review.save_triage("error:a1", "error", "test", "my bad-key test")
    item = review.findings()["items"][0]
    assert (item["status"], item["note"]) == ("test", "my bad-key test")
    assert review.open_count() == 0
    with pytest.raises(ValueError):
        review.save_triage("error:a1", "error", "maybe", None)


def test_add_eval_case_writes_a_case_and_marks_the_finding(temp_store):
    log("a5", route="market_data", answer="SNP isn't a US ticker; the S&P 500 is tracked by SPY.")
    monitoring.log_tool_call("a5", "get_market_data", {"symbol": "SNP"}, False, 10, None, "not_found")
    finding = review.findings()["items"][0]
    case = review.add_eval_case(finding["id"], "איך הלך ה-S&P 500?", "Uses SPY or VOO, explains the index.", "tool_error")
    again = review.add_eval_case(finding["id"], "איך הלך ה-S&P 500?", "Edited expectation.", "tool_error")
    assert case["id"] == again["id"] == "review_001"
    saved = json.loads(review.ADDED_CASES.read_text(encoding="utf-8"))
    assert len(saved) == 1 and saved[0]["expected"] == "Edited expectation."
    assert review.findings()["items"][0]["eval_case"] == "review_001"


def test_every_finding_carries_its_answer_id(temp_store):
    log("a7", feedback="down", feedback_reason="לא נכון")
    [item] = review.findings()["items"]
    assert item["answer_id"] == "a7"
