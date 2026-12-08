"""search_blink_site: web search limited to heyblink.com, for help topics the summary doesn't cover."""
from openai import OpenAI

from config import settings
from guard import strip_citation_markers
from knowledge import find_urls

ALLOWED_DOMAINS = ["heyblink.com"]
NOT_FOUND = "NOT_FOUND"

TOOL_SPEC = {
    "type": "function",
    "name": "search_blink_site",
    "description": (
        "Search Blink's official website (heyblink.com) for a help topic that the Blink help summary does not cover. "
        "ALWAYS call this before telling the user that the summary doesn't cover a Blink topic or before referring "
        "them to support for a how-to question. Returns findings with source links, or found=false. "
        "Never use it for prices or general news."
    ),
    "parameters": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "What to look up, in Hebrew or English."}},
        "required": ["query"],
        "additionalProperties": False,
    },
    "strict": True,
}

_INSTRUCTIONS = (
    "Search heyblink.com and report only what Blink's own pages say about the query, in Hebrew, in up to 5 short "
    "bullet points, each with its source URL. Do not add knowledge from elsewhere. If the pages don't answer the "
    f"query, reply with exactly {NOT_FOUND}."
)


def search_blink_site(client: OpenAI, query: str) -> dict:
    """Returns {"model": result for the LLM, "sources": [...], "usage": (in, out), "searches": n}."""
    response = client.responses.create(
        model=settings.model,
        instructions=_INSTRUCTIONS,
        input=query,
        tools=[{"type": "web_search", "filters": {"allowed_domains": ALLOWED_DOMAINS}}],
    )
    text = strip_citation_markers(response.output_text).strip()
    sources = []
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            for ann in getattr(part, "annotations", None) or []:
                if getattr(ann, "url", None):
                    sources.append({"url": ann.url, "title": getattr(ann, "title", None)})
    sources += [{"url": u, "title": None} for u in find_urls(text) if "heyblink.com" in u]

    found = bool(text) and NOT_FOUND not in text
    searches = sum(1 for item in response.output if item.type == "web_search_call")
    usage = (response.usage.input_tokens, response.usage.output_tokens) if response.usage else (0, 0)
    return {
        "model": {"found": found, "findings": text if found else None, "sources": [s["url"] for s in sources]},
        "sources": sources if found else [],
        "usage": usage,
        "searches": searches,
    }
