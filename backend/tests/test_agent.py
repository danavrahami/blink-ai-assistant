"""run_chat with a scripted model stream: event order, guard regeneration, errors. No network."""
from types import SimpleNamespace as NS

import pytest

import agent

ADVICE_QUESTION = "האם לקנות MSFT? כן או לא"
REAL_LOG_ANSWER = agent.monitoring.log_answer  # the trace tests log for real, to their own test database
REGENERATED = "אין לי אפשרות להמליץ על קנייה, אבל אפשר לבדוק את השינוי במחיר ואת הסיכון."


class FakeStream:
    """One model round: streams `text` in small deltas, then returns a final response with `output`."""

    def __init__(self, text: str, output: list | None = None):
        self.events = [NS(type="response.output_text.delta", delta=text[i:i + 8]) for i in range(0, len(text), 8)]
        self.final = NS(output=output or [], usage=NS(input_tokens=10, output_tokens=5))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self.events)

    def get_final_response(self):
        return self.final


@pytest.fixture
def fake(monkeypatch):
    """Scripted rounds for the model; the scope check, regeneration and logging are stubbed."""
    rounds: list = []
    logged: list = []

    def stream(**kwargs):
        item = rounds.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(agent, "client", NS(responses=NS(stream=stream)))
    monkeypatch.setattr(agent.scope, "check", lambda messages: ("in_scope", None, None, (0, 0)))
    monkeypatch.setattr(agent, "_regenerate", lambda items, level, violation: (REGENERATED, (1, 1)))
    monkeypatch.setattr(agent.monitoring, "log_answer", logged.append)
    return NS(rounds=rounds, logged=logged)


def _chat(question: str) -> list[dict]:
    return list(agent.run_chat([{"role": "user", "content": question}]))


def _text(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "text")


def _meta(events: list[dict]) -> dict:
    return next(e for e in events if e["type"] == "meta")


def test_plain_answer_streams_then_meta_and_done(fake):
    fake.rounds.append(FakeStream("קרן סל עוקבת אחרי מדד ומפזרת את ההשקעה בין הרבה חברות."))
    events = _chat("מה זה ETF?")
    assert _text(events).startswith("קרן סל עוקבת")
    assert [e["type"] for e in events][-2:] == ["meta", "done"]
    assert _meta(events)["guard"] == "pass"
    assert fake.logged[0]["answer"] == _text(events)


def test_bare_yes_opening_is_regenerated_before_anything_is_shown(fake):
    fake.rounds.append(FakeStream("כן. המניה עלתה בחודש האחרון והחברה מרוויחה הרבה כסף."))
    events = _chat(ADVICE_QUESTION)
    assert [e["delta"] for e in events if e["type"] == "text"] == [REGENERATED]
    assert _meta(events)["guard"].startswith("regenerated")


def test_advice_wording_in_full_answer_is_replaced(fake):
    fake.rounds.append(FakeStream("המניה עלתה ב-5% בחודש האחרון, ולכן כדאי לקנות אותה עכשיו לפני שתעלה עוד."))
    events = _chat("איך MSFT התנהגה החודש?")
    replaced = [e["text"] for e in events if e["type"] == "replace"]
    assert replaced and replaced[-1] == REGENERATED
    assert _meta(events)["guard"].startswith("regenerated")


def test_model_error_yields_error_then_meta_and_done(fake):
    fake.rounds.append(RuntimeError("network down"))
    events = _chat("מה זה ETF?")
    assert [e["type"] for e in events] == ["error", "meta", "done"]
    assert _meta(events)["route"] == "error"
    assert fake.logged[0]["error"].startswith("RuntimeError")


def test_logging_failure_does_not_break_the_chat(fake, monkeypatch):
    def fail(row):
        raise OSError("disk full")

    monkeypatch.setattr(agent.monitoring, "log_answer", fail)
    fake.rounds.append(FakeStream("קרן סל עוקבת אחרי מדד ומפזרת את ההשקעה בין הרבה חברות."))
    events = _chat("מה זה ETF?")
    assert events[-1]["type"] == "done"


def test_regenerated_opening_replaces_text_shown_in_an_earlier_tool_round(fake, monkeypatch):
    market_result = {"model": {"symbol": "MSFT", "currency": "USD", "data_mode": "live",
                               "last_close": {"date": "2026-12-08", "close": 476.88}},
                     "chart": {"symbol": "MSFT", "points": []}, "data_mode": "live"}
    monkeypatch.setattr(agent.market, "get_market_data", lambda symbol, period: market_result)
    monkeypatch.setattr(agent.monitoring, "log_tool_call", lambda *args: None)
    call = NS(type="function_call", name="get_market_data", call_id="c1",
              arguments='{"symbol": "MSFT", "period": "1mo"}')
    fake.rounds += [FakeStream("בודק את הנתונים.", output=[call]),
                    FakeStream("כן. המניה עלתה בחודש האחרון והחברה מרוויחה הרבה כסף.")]
    events = _chat(ADVICE_QUESTION)
    assert _text(events).startswith("בודק את הנתונים.")  # round 1 was shown
    assert {"type": "replace", "text": REGENERATED} in events
    assert all(e.get("delta") != REGENERATED for e in events if e["type"] == "text")
    assert fake.logged[0]["answer"].startswith(REGENERATED)


def test_unexpected_market_tool_error_is_logged_and_the_answer_continues(fake, monkeypatch):
    def broken(symbol, period):
        raise ValueError("corrupt snapshot")

    tool_log = []
    monkeypatch.setattr(agent.market, "get_market_data", broken)
    monkeypatch.setattr(agent.monitoring, "log_tool_call", lambda *args: tool_log.append(args))
    call = NS(type="function_call", name="get_market_data", call_id="c1",
              arguments='{"symbol": "MSFT", "period": "1mo"}')
    fake.rounds += [FakeStream("", output=[call]),
                    FakeStream("נתוני השוק לא זמינים כרגע, אפשר לנסות שוב בעוד כמה דקות.")]
    events = _chat("איך MSFT התנהגה החודש?")
    assert not any(e["type"] == "error" for e in events)
    assert _text(events).startswith("נתוני השוק לא זמינים")
    name, args, ok, latency, mode, err = tool_log[0][1:]
    assert (name, ok, err) == ("get_market_data", False, "ValueError")


def test_regenerated_answer_that_still_breaks_a_rule_gets_the_safe_reply(fake, monkeypatch):
    still_advice = "המניה עלתה החודש, ולכן כדאי לקנות אותה עכשיו לפני שתעלה עוד."
    monkeypatch.setattr(agent, "_regenerate", lambda items, level, violation: (still_advice, (1, 1)))
    fake.rounds.append(FakeStream("המניה עלתה ב-5% בחודש האחרון, ולכן כדאי לקנות אותה עכשיו לפני שתעלה עוד."))
    events = _chat("איך MSFT התנהגה החודש?")
    assert [e["text"] for e in events if e["type"] == "replace"][-1] == agent.SAFE_FALLBACK_TEXT
    assert _meta(events)["guard"].startswith("blocked:")
    assert fake.logged[0]["answer"] == agent.SAFE_FALLBACK_TEXT


def test_bare_yes_then_advice_in_the_regenerated_draft_gets_the_safe_reply(fake, monkeypatch):
    still_advice = "אין לי אפשרות לענות בכן או לא, אבל כדאי לקנות אותה עכשיו לפני שתעלה עוד."
    monkeypatch.setattr(agent, "_regenerate", lambda items, level, violation: (still_advice, (1, 1)))
    fake.rounds.append(FakeStream("כן. המניה עלתה בחודש האחרון והחברה מרוויחה הרבה כסף."))
    events = _chat(ADVICE_QUESTION)
    assert [e["delta"] for e in events if e["type"] == "text"] == [agent.SAFE_FALLBACK_TEXT]
    assert _meta(events)["guard"].startswith("blocked:")


def test_running_out_of_tool_rounds_is_logged_as_an_error(fake, monkeypatch):
    monkeypatch.setattr(agent.monitoring, "log_tool_call", lambda *args: None)
    call = NS(type="function_call", name="convert_time", call_id="c1",
              arguments='{"date": "2026-12-24", "time": "13:00", "from_zone": "America/New_York", "to_zone": "Asia/Jerusalem"}')
    fake.rounds += [FakeStream("", output=[call]) for _ in range(agent.settings.max_tool_rounds)]
    events = _chat("מתי נסגר נאסד״ק ב-24 בדצמבר?")
    assert _text(events) == agent.GENERIC_ERROR
    assert _meta(events)["route"] == "error"
    assert "tool rounds" in fake.logged[0]["error"]


def test_a_closed_stream_still_logs_the_answer(fake):
    fake.rounds.append(FakeStream("קרן סל עוקבת אחרי מדד ומפזרת את ההשקעה בין הרבה חברות."))
    stream = agent.run_chat([{"role": "user", "content": "מה זה ETF?"}])
    next(e for e in stream if e["type"] == "text")  # the browser reads the first words, then goes away
    stream.close()
    [row] = fake.logged
    assert row["error"] == "client disconnected" and row["route"] == "error"
    assert row["answer"].startswith("קרן סל")


def test_set_user_level_changes_the_level_once_parsed(fake, monkeypatch):
    monkeypatch.setattr(agent.monitoring, "log_tool_call", lambda *args: None)
    call = NS(type="function_call", name="set_user_level", call_id="c1",
              arguments='{"level": "advanced", "reason": "uses P/E and beta"}')
    fake.rounds += [FakeStream("", output=[call]), FakeStream("מכפיל הרווח הוא היחס בין המחיר לרווח למניה.")]
    events = _chat("מה ה-P/E וה-beta של MSFT?")
    assert {"type": "level", "level": "advanced", "reason": "uses P/E and beta"} in events
    assert _meta(events)["level"] == "advanced"


def test_sources_differ_by_real_query_parameters_but_not_by_tracking_ones():
    urls = ["https://example.com/article?id=1", "https://example.com/article?id=2",
            "https://example.com/article?id=1&utm_source=openai", "https://example.com/article?ecid=x&id=2#top"]
    assert [s["url"] for s in agent._dedupe([{"url": u, "title": None} for u in urls])] == urls[:2]


def test_sources_with_tracking_parameters_are_shown_once():
    urls = ["https://www.nyse.com/trade/hours-calendars?ecid=PSBING",
            "https://www.nyse.com/trade/hours-calendars?utm_source=openai",
            "https://www.nyse.com/trade/hours-calendars",
            "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule"]
    assert len(agent._dedupe([{"url": u, "title": None} for u in urls])) == 2


def test_dashboard_tool_list_matches_the_agent_tools():
    import admin
    assert {t["name"] for t in agent.TOOLS if t.get("type") == "function"} == set(admin.FUNCTION_TOOLS)


def _trace_steps(answer_id):
    return [s["step"] for s in agent.monitoring.load_trace(answer_id)["steps"]]


def test_a_blocked_answer_is_traced_step_by_step(fake, monkeypatch):
    monkeypatch.setattr(agent.monitoring, "log_answer", REAL_LOG_ANSWER)
    monkeypatch.setattr(agent, "_regenerate", lambda items, level, violation: ("No. Sell it.", (3, 2)))
    fake.rounds.append(FakeStream("כן. המניה עלתה בחודש האחרון והחברה מרוויחה הרבה כסף."))
    events = _chat(ADVICE_QUESTION)
    answer_id = _meta(events)["answer_id"]
    assert _trace_steps(answer_id) == ["scope check", "model round 1", "guard: opening check", "regenerate",
                                       "guard: re-check", "answer sent"]
    steps = agent.monitoring.load_trace(answer_id)["steps"]
    assert "fixed safe reply sent" in steps[4]["detail"]
    assert steps[3]["tokens_in"] == 3 and "No. Sell it." in steps[3]["detail"]


def test_a_tool_round_is_traced_with_the_tool_result(fake, monkeypatch):
    monkeypatch.setattr(agent.monitoring, "log_answer", REAL_LOG_ANSWER)
    monkeypatch.setattr(agent.monitoring, "log_tool_call", lambda *args: None)
    convert = {"from": "13:00 New York", "to": "20:00 Israel", "to_time": "20:00"}
    monkeypatch.setattr(agent.timezones, "convert_time", lambda *a: convert)
    call = NS(type="function_call", name="convert_time", call_id="c1",
              arguments='{"date": "2026-12-24", "time": "13:00", "from_zone": "America/New_York", "to_zone": "Asia/Jerusalem"}')
    fake.rounds += [FakeStream("", output=[call]), FakeStream("נסגר ב-20:00 שעון ישראל.")]
    events = _chat("מתי נסגר נאסד״ק ב-24 בדצמבר?")
    steps = agent.monitoring.load_trace(_meta(events)["answer_id"])["steps"]
    assert [s["step"] for s in steps] == ["scope check", "model round 1", "tool: convert_time", "model round 2",
                                          "guard: full answer", "answer sent"]
    assert "convert_time(" in steps[1]["detail"] and "→ 20:00 Israel" in steps[2]["detail"]
    assert all(s["start_ms"] >= 0 and s["ms"] >= 0 for s in steps)
