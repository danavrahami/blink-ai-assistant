"""Scope check before answering: is the question about investing, markets or Blink?

A prompt rule alone was not enough: for "what's the weather tomorrow" the model searched the web and reported the
forecast (4 of 6 evaluation runs). This small, separate call decides first, so search results can't pull the
answer off topic. It fails open: if the check errors, the question goes to the assistant as usual.

The same call also reads the user's knowledge level. Asked through a prompt rule (the set_user_level tool), the
model never switched a beginner to advanced on a first options question (0 of 6 runs); a required field here does.
"""
import json

from openai import OpenAI

from config import settings

client = OpenAI(api_key=settings.openai_api_key)

_INSTRUCTIONS = """\
You check whether a user's message to Blinky is in scope. Blinky is the assistant of Blink, an app for investing \
in US stocks and ETFs. In scope: investing, stocks, ETFs, markets and exchanges (hours, holidays), the economy \
(inflation, interest rates), personal finance, taxes on investments, financial news, and using the Blink app or \
contacting Blink. Also in scope: greetings, thanks, and short follow-ups that continue the conversation.

Return:
- "in_scope" when the message is in scope, or when unsure.
- "out_of_scope" when the whole message is clearly about something else (weather, recipes, sports, travel, \
homework, coding, health).
- "mixed" when any part of the message asks about an unrelated topic and another part is in scope, e.g. "Will it \
rain in New York on Friday, and is the exchange open that day?". Put the unrelated part in a few English words in \
"unrelated".
Judge each part of the message separately; a market question next to it does not make the unrelated part in scope.

Also return "level", the user's investing knowledge as their messages show it:
- "advanced" when the user correctly uses advanced terms: options strategies (covered call, protective put), \
implied volatility, Greeks, short selling, margin, P/E or yield analysis.
- "intermediate" when the user knows the basics (order types, ETFs, dividends) and asks beyond them.
- "beginner" only when the user says they are new, or asks what a basic term (stock, ETF) means.
- "unchanged" otherwise, including greetings and short follow-ups."""

_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["in_scope", "out_of_scope", "mixed"]},
        "unrelated": {"type": "string"},
        "level": {"type": "string", "enum": ["beginner", "intermediate", "advanced", "unchanged"]},
    },
    "required": ["verdict", "unrelated", "level"],
    "additionalProperties": False,
}

MIXED_NOTE = (
    "\n\n# Scope for this message\nThe user also asked about something outside your scope ({unrelated}). Do not "
    "search for it or give that information; say in one short sentence that it is outside your scope, and answer "
    "the part about investing, markets or Blink."
)


def check(messages: list[dict]) -> tuple[str, str, str, tuple[int, int]]:
    """Returns (verdict, unrelated part, level signal, (tokens in, tokens out)). Looks at the last few turns."""
    recent = [m for m in messages if m.get("role") in ("user", "assistant")][-4:]
    conversation = "\n".join(f"{m['role']}: {str(m.get('content', ''))[:600]}" for m in recent)
    try:
        response = client.responses.create(
            model=settings.model,
            instructions=_INSTRUCTIONS,
            input=conversation,
            reasoning={"effort": "none"},
            text={"format": {"type": "json_schema", "name": "scope", "schema": _SCHEMA, "strict": True}},
        )
        result = json.loads(response.output_text)
        usage = (response.usage.input_tokens, response.usage.output_tokens) if response.usage else (0, 0)
        return result["verdict"], result["unrelated"], result["level"], usage
    except Exception:
        return "in_scope", "", "unchanged", (0, 0)


def new_level(current: str, signal: str, levels) -> str | None:
    """The level to switch to, or None when the signal is 'unchanged', unknown or the same as the current level."""
    return signal if signal in levels and signal != current else None
