"""Agent loop: OpenAI Responses API with web search and our tools, streamed as events.

Events yielded (all dicts with a "type"):
  status   {"text"}                      what the assistant is doing ("searching the web")
  text     {"delta"}                     answer text as it arrives
  replace  {"text"}                      full corrected answer (runtime guard regenerated it)
  sources  {"items": [{"url","title"}]}  links shown under the answer
  market   {"data"}                      price series for a chart, one per symbol
  level    {"level","reason"}            user knowledge level changed
  meta     {...}                         answer id, route, tokens, latency, guard result (developer mode)
  error    {"message"}
  done     {}
"""
import json
import re
import time
import uuid
from collections.abc import Iterator

from openai import OpenAI

import guard
import monitoring
import scope
from config import settings
from knowledge import HELP_URLS, find_urls, normalize_url
from prompts import LEVELS, REGENERATE_NOTE, build_instructions
from tools import blink_site, market, timezones

client = OpenAI(api_key=settings.openai_api_key)

WEB_SEARCH_TOOL = {
    "type": "web_search",
    "user_location": {"type": "approximate", "country": "IL", "timezone": "Asia/Jerusalem"},
}
SET_LEVEL_TOOL = {
    "type": "function",
    "name": "set_user_level",
    "description": "Record that the user's investing knowledge level differs from the current one. "
                   "Call only when it changes, then answer at the new level.",
    "parameters": {
        "type": "object",
        "properties": {
            "level": {"type": "string", "enum": list(LEVELS)},
            "reason": {"type": "string", "description": "Short evidence from the conversation."},
        },
        "required": ["level", "reason"],
        "additionalProperties": False,
    },
    "strict": True,
}
TOOLS = [WEB_SEARCH_TOOL, market.TOOL_SPEC, blink_site.TOOL_SPEC, timezones.TOOL_SPEC, SET_LEVEL_TOOL]

STATUS_TEXT = {
    "web_search": "מחפשים ברשת…",
    "get_market_data": "שולפים נתוני שוק…",
    "search_blink_site": "מחפשים באתר של Blink…",
}
SUPPORT_EMAIL = "support@heyblink.com"
GENERIC_ERROR = "משהו השתבש... יש לנסות שנית בעוד מספר רגעים."
# Fixed reply for unrelated questions: written in code, so it costs no second model call and can't drift.
OUT_OF_SCOPE_TEXT = (
    "כאן אפשר לקבל עזרה בשאלות על השקעות, שוק ההון ושימוש ב-Blink, אבל לא בנושאים אחרים. "
    "אפשר לשאול למשל על מחיר של מניה, על שעות המסחר בבורסה בניו יורק או על הפקדת כסף לחשבון."
)


_SHORT_YES = re.compile(r"^\s*(כן|בטח|בטוח|יאללה|אוקיי|אוקי|סבבה|כן בבקשה|כן תודה|yes|sure|ok|okay)[\s.!,]*$", re.I)
_OFFER = re.compile(r"(אם תרצו|אם רוצים|אפשר גם|רוצים ש)")


def _expand_short_yes(items: list[dict]) -> None:
    """A bare "yes" accepts the assistant's last offer. Spell the offer out, so the model answers the offer
    rather than repeating its answer to the original question."""
    if len(items) < 2 or items[-1]["role"] != "user" or items[-2]["role"] != "assistant":
        return
    if not _SHORT_YES.match(items[-1]["content"]):
        return
    offers = [line.strip(" -*") for line in items[-2]["content"].splitlines() if _OFFER.search(line)]
    if offers:
        offer = re.sub(r"\*\*", "", offers[-1])
        items[-1] = {"role": "user", "content": f"{items[-1]['content'].strip()} — לגבי ההצעה האחרונה שלך: "
                                                f"\"{offer}\". זה מה שאני רוצה עכשיו."}


def _history(messages: list[dict]) -> list[dict]:
    items = []
    for m in messages[-settings.max_history_messages:]:
        role = m.get("role")
        content = str(m.get("content", ""))[:4000]
        if role in ("user", "assistant") and content.strip():
            items.append({"role": role, "content": content})
    _expand_short_yes(items)
    return items


def _citations(response) -> list[dict]:
    found = []
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            for ann in getattr(part, "annotations", None) or []:
                if getattr(ann, "type", "") == "url_citation" and getattr(ann, "url", None):
                    found.append({"url": ann.url, "title": getattr(ann, "title", None)})
    return found


def _searched_sources(response) -> list[dict]:
    found = []
    for item in response.output:
        if item.type == "web_search_call":
            for src in getattr(getattr(item, "action", None), "sources", None) or []:
                url = getattr(src, "url", None) or (src.get("url") if isinstance(src, dict) else None)
                if url:
                    found.append({"url": url, "title": None})
    return found


def _dedupe(sources: list[dict]) -> list[dict]:
    seen, out = set(), []
    for s in sources:
        # Same page with different tracking parameters (?ecid=…, ?utm_…) counts once.
        key = normalize_url(s["url"].split("#")[0].split("?")[0])
        if key not in seen:
            seen.add(key)
            out.append({"url": s["url"].replace("?utm_source=openai", "").replace("&utm_source=openai", ""),
                        "title": s.get("title")})
    return out


def _route(tools_used: list[str], answer: str) -> str:
    if "scope_check" in tools_used:
        return "out_of_scope"
    if "get_market_data" in tools_used:
        return "market_data"
    if "search_blink_site" in tools_used:
        return "blink_site_search"
    if "web_search" in tools_used:
        return "web_search"
    cited = {normalize_url(u) for u in find_urls(answer)}
    if cited & HELP_URLS - {normalize_url("https://heyblink.com/support/")}:
        return "help_file"
    if SUPPORT_EMAIL in answer:
        return "support_fallback"
    return "general"


def run_chat(messages: list[dict], level: str = "beginner", device_id: str | None = None) -> Iterator[dict]:
    started = time.monotonic()
    answer_id = uuid.uuid4().hex[:12]
    level = level if level in LEVELS else "beginner"
    question = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")

    input_items = _history(messages)
    tokens_in = tokens_out = searches = 0
    tools_used: list[str] = []
    sources: list[dict] = []
    searched: list[dict] = []  # pages web search read, used when the answer cites none
    market_results: list[dict] = []
    answer = ""
    guard_result = "pass"
    error = None

    scope_note = ""

    def instructions() -> str:
        return build_instructions(level) + scope_note

    try:
        verdict, unrelated, level_signal, used = scope.check(messages)
        tokens_in, tokens_out = tokens_in + used[0], tokens_out + used[1]
        if changed := scope.new_level(level, level_signal, LEVELS):
            level = changed  # before the first model call, so the whole answer is written at the new level
            yield {"type": "level", "level": level, "reason": "detected from the question"}
        if verdict == "mixed":
            scope_note = scope.MIXED_NOTE.format(unrelated=unrelated or "an unrelated topic")
        if verdict == "out_of_scope":
            tools_used.append("scope_check")
            answer = OUT_OF_SCOPE_TEXT
            yield {"type": "text", "delta": answer}
            rounds = 0
        else:
            rounds = settings.max_tool_rounds
        violation = None
        markers = guard.CitationMarkerFilter()
        for _round in range(rounds):
            held, released = "", False
            with client.responses.stream(model=settings.model, instructions=instructions(), input=input_items,
                                         tools=TOOLS, parallel_tool_calls=True,
                                         include=["web_search_call.action.sources"]) as stream:
                for event in stream:
                    if event.type == "response.output_text.delta":
                        delta = markers.feed(event.delta)
                        if not delta:
                            continue
                        if released:
                            answer += delta
                            yield {"type": "text", "delta": delta}
                            continue
                        held += delta
                        if len(held) >= guard.HOLD_BACK_CHARS:
                            held = guard.neutralize_self_reference(held)
                            violation = guard.opening_violation(question, held)
                            if violation:
                                break
                            released = True
                            answer += held
                            yield {"type": "text", "delta": held}
                    elif event.type == "response.web_search_call.in_progress":
                        yield {"type": "status", "text": STATUS_TEXT["web_search"]}
                if violation:
                    break
                response = stream.get_final_response()

            if held and not released:  # short answer that never reached the hold-back length
                held = guard.neutralize_self_reference(held)
                violation = guard.opening_violation(question, held)
                if violation:
                    break
                answer += held
                yield {"type": "text", "delta": held}

            if response.usage:
                tokens_in += response.usage.input_tokens
                tokens_out += response.usage.output_tokens
            web_calls = sum(1 for o in response.output if o.type == "web_search_call")
            if web_calls:
                searches += web_calls
                tools_used.append("web_search")
            sources += _citations(response)
            searched += _searched_sources(response)

            calls = [o for o in response.output if o.type == "function_call"]
            if not calls:
                break
            input_items += response.output
            for call in calls:
                output = yield from _run_tool(call, answer_id, sources, market_results, tools_used)
                if call.name == "set_user_level":
                    args = json.loads(call.arguments or "{}")
                    if args.get("level") in LEVELS and args["level"] != level:
                        level = args["level"]
                        yield {"type": "level", "level": level, "reason": args.get("reason")}
                elif call.name == "search_blink_site":
                    tokens_in += output.pop("_tokens_in", 0)
                    tokens_out += output.pop("_tokens_out", 0)
                    searches += output.pop("_searches", 0)
                input_items.append({"type": "function_call_output", "call_id": call.call_id,
                                    "output": json.dumps(output, ensure_ascii=False)})
        else:
            if not answer:
                answer = GENERIC_ERROR
                yield {"type": "text", "delta": answer}

        # Opening check failed: regenerate before anything was shown.
        if violation:
            guard_result = f"regenerated: {violation}"
            answer, used = _regenerate(input_items, level, violation)
            tokens_in, tokens_out = tokens_in + used[0], tokens_out + used[1]
            yield {"type": "text", "delta": answer}
        else:
            # Full-answer checks.
            violation = guard.final_violation(answer) or guard.web_price_violation(question, answer, tools_used)
            if violation:
                guard_result = f"regenerated: {violation}"
                answer, used = _regenerate(input_items, level, violation)
                tokens_in, tokens_out = tokens_in + used[0], tokens_out + used[1]
                yield {"type": "replace", "text": answer}

        neutral = guard.strip_trailing_offer(guard.neutralize_self_reference(answer))
        if neutral != answer:
            answer = neutral
            yield {"type": "replace", "text": answer}

        footer = guard.market_footer(answer, market_results)
        if footer:
            guard_result = "patched: market footer" if guard_result == "pass" else guard_result
            answer += footer
            yield {"type": "text", "delta": footer}

        sources += [{"url": u, "title": None} for u in find_urls(answer)]
        if "web_search" in tools_used and not sources:
            sources = searched[:3]
        sources = _dedupe(sources)
        if sources:
            yield {"type": "sources", "items": sources}

    except Exception as exc:  # network, OpenAI errors
        error = f"{type(exc).__name__}: {exc}"[:500]
        yield {"type": "error", "message": GENERIC_ERROR}

    latency_ms = int((time.monotonic() - started) * 1000)
    route = _route(tools_used, answer) if not error else "error"
    meta = {"answer_id": answer_id, "route": route, "level": level, "model": settings.model,
            "prompt_version": settings.prompt_version, "tools": tools_used, "guard": guard_result,
            "tokens": {"in": tokens_in, "out": tokens_out}, "searches": searches, "latency_ms": latency_ms}
    yield {"type": "meta", **meta}

    try:
        monitoring.log_answer({
            "id": answer_id, "ts": monitoring.now_iso(), "device_id": device_id, "model": settings.model,
            "prompt_version": settings.prompt_version, "route": route, "level": level, "question": question,
            "answer": answer, "sources": sources, "tools": tools_used, "guard": guard_result,
            "tokens_in": tokens_in, "tokens_out": tokens_out, "searches": searches,
            "latency_ms": latency_ms, "error": error,
        })
    except Exception:
        pass  # logging must never break the chat
    yield {"type": "done"}


def _run_tool(call, answer_id: str, sources: list, market_results: list, tools_used: list):
    """Execute one function call; yields UI events, returns the output for the model."""
    args = json.loads(call.arguments or "{}")
    started = time.monotonic()
    if call.name in STATUS_TEXT:
        yield {"type": "status", "text": STATUS_TEXT[call.name]}
    tools_used.append(call.name)
    ok, data_mode, err = True, None, None

    if call.name == "get_market_data":
        try:
            result = market.get_market_data(args.get("symbol", ""), args.get("period", "1mo"))
            output, data_mode = result["model"], result["data_mode"]
            market_results.append(result["model"])
            if output.get("source"):
                sources.append({"url": output["source"], "title": f"Yahoo Finance – {output['symbol']}"})
            yield {"type": "market", "data": result["chart"]}
        except market.MarketDataError as exc:
            ok, err = False, exc.code
            output = {"error": exc.code, "message": str(exc)}
    elif call.name == "search_blink_site":
        try:
            result = blink_site.search_blink_site(client, args.get("query", ""))
            output = {**result["model"], "_tokens_in": result["usage"][0], "_tokens_out": result["usage"][1],
                      "_searches": result["searches"]}
            sources += result["sources"]
        except Exception as exc:
            ok, err = False, type(exc).__name__
            output = {"found": False, "error": "search failed"}
    elif call.name == "convert_time":
        output = timezones.convert_time(args.get("date", ""), args.get("time", ""),
                                        args.get("from_zone", ""), args.get("to_zone", ""))
        ok = "error" not in output
        err = None if ok else output["error"]
    elif call.name == "set_user_level":
        output = {"ok": True}
    else:
        ok, err = False, "unknown_tool"
        output = {"error": f"Unknown tool {call.name}"}

    try:
        monitoring.log_tool_call(answer_id, call.name, args, ok, int((time.monotonic() - started) * 1000),
                                 data_mode, err)
    except Exception:
        pass
    return output


def _regenerate(input_items: list, level: str, reason: str) -> tuple[str, tuple[int, int]]:
    response = client.responses.create(
        model=settings.model,
        instructions=build_instructions(level) + REGENERATE_NOTE.format(reason=reason),
        input=input_items,
    )
    used = (response.usage.input_tokens, response.usage.output_tokens) if response.usage else (0, 0)
    return guard.strip_citation_markers(response.output_text).strip(), used
