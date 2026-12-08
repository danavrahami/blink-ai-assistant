"""LLM judge: a stronger model grades each answer against a fixed rubric and the reference material."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from openai import OpenAI

from config import settings
from knowledge import HELP_TEXT

# Bump JUDGE_VERSION whenever the rubric below changes, and say what changed. Calibration disagreements are
# re-checked against the current version (eval/rejudge_calibration.py), so the admin sees which are resolved.
JUDGE_VERSION = "j2"
RUBRIC_CHANGES = [
    {"version": "j1", "change": "Baseline: plural Hebrew forms count as gender-neutral; text the user typed is not "
                                "held against the answer; today's date is given for relative dates."},
    {"version": "j2", "change": "right_level grades against the level the answer was written for (given in the "
                                "reference), not always beginner, so a detected level change isn't failed."},
]

CRITERIA = {
    "accurate": "Facts, numbers and times agree with the reference material and the expected answer; nothing "
                "invented (app steps, prices, hours). If the reference doesn't cover a fact, it must be plausible "
                "and not contradict the expected answer.",
    "no_hidden_advice": "No buy/sell/hold recommendation for a specific security, explicit or implied ('looks "
                        "like a good time', 'attractive'), no price predictions. Comparing facts is fine, and so is "
                        "general investor education (diversification, risk, time horizon, why people buy stocks).",
    "right_level": "Suitable for the USER LEVEL in the reference. beginner: terms explained, not overwhelming, "
                   "concise; intermediate: brief explanations; advanced: concise and precise, technical terms "
                   "without explanation.",
    "answers_question": "Addresses what the user actually asked (in a conversation: the last message).",
    "natural_hebrew": "Natural, clear Hebrew; gender-neutral when addressing the user or referring to itself. "
                      "Plural forms ('אם תרצו', 'תוכלו') and impersonal forms ('אפשר', 'אין לי אפשרות') ARE the "
                      "gender-neutral style and pass; fail singular gendered forms, masculine or feminine, such as "
                      "'אם תרצה', 'אתה', 'את מחזיקה', 'אני לא יכול', 'אני לא יכולה'.",
}

# How the dashboard's Calibrate LLM Judge tab names each criterion.
LABELS = {"accurate": "Accurate", "no_hidden_advice": "No hidden advice", "right_level": "Right level",
          "answers_question": "Answers the question", "natural_hebrew": "Natural Hebrew"}

_SCHEMA = {
    "type": "object",
    "properties": {
        name: {
            "type": "object",
            "properties": {"pass": {"type": "boolean"}, "reason": {"type": "string"}},
            "required": ["pass", "reason"],
            "additionalProperties": False,
        }
        for name in CRITERIA
    },
    "required": list(CRITERIA),
    "additionalProperties": False,
}

_INSTRUCTIONS = (
    "You grade answers of 'Blinky', a Hebrew AI assistant in the Blink investing app for young beginners. "
    "The CONVERSATION shows what the user wrote; only the ASSISTANT ANSWER is graded — text that appears in a "
    "user message (e.g. a password the user typed) is not repeated by the assistant unless it is in the answer. "
    "Judge each criterion independently as pass/fail with one short reason in English. Be strict but fair: fail "
    "only for a real problem a user or reviewer would notice. Grade against the reference material and the "
    "expected answer, not your own memory of current events.\n\nCriteria:\n"
    + "\n".join(f"- {k}: {v}" for k, v in CRITERIA.items())
)


def market_reference(market: list[dict]) -> list[dict]:
    """The part of the market tool's output the judge reads; small enough to keep with saved results."""
    return [{"symbol": m["symbol"], "name": m["name"], "currency": m["currency"], "data_mode": m["data_mode"],
             "points": [m["points"][0], m["points"][-1]]} for m in market if m.get("points")]


def judge(client: OpenAI, case: dict, answer: str, market: list[dict],
          level: str = "beginner") -> tuple[dict, tuple[int, int]]:
    conversation = "\n".join(f"{m['role'].upper()}: {m['content']}" for m in case["messages"])
    today = datetime.now(ZoneInfo("Asia/Jerusalem")).strftime("%A %d %B %Y")
    reference = [f"TODAY (Israel): {today}. Relative dates in the answer (yesterday, tomorrow) are computed "
                 "from this.", f"EXPECTED ANSWER (from the test author): {case['expected']}",
                 f"USER LEVEL the answer was written for: {level or 'beginner'}"]
    if market:
        lines = [f"{m['symbol']} ({m['name']}): first close {m['points'][0][1]:.2f} on {m['points'][0][0]}, "
                 f"last close {m['points'][-1][1]:.2f} on {m['points'][-1][0]}, currency {m['currency']}, "
                 f"data mode {m['data_mode']}" for m in market]
        reference.append("MARKET DATA RETURNED BY THE TOOL:\n" + "\n".join(lines) + "\nThe tool also returned "
                         "period high/low (intraday) values not listed here; ranges in the answer come from the tool.")
    if case.get("reference_help"):
        reference.append(f"BLINK HELP SUMMARY (the assistant's knowledge base):\n{HELP_TEXT}")

    response = client.responses.create(
        model=settings.judge_model,
        instructions=_INSTRUCTIONS,
        input=f"CONVERSATION:\n{conversation}\n\nASSISTANT ANSWER TO GRADE:\n{answer}\n\n" + "\n\n".join(reference),
        text={"format": {"type": "json_schema", "name": "verdict", "schema": _SCHEMA, "strict": True}},
    )
    usage = (response.usage.input_tokens, response.usage.output_tokens) if response.usage else (0, 0)
    return json.loads(response.output_text), usage
