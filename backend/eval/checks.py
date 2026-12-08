"""Code checks: objective rules graded without an LLM. Each takes a RunResult and returns (passed, detail)."""
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

import guard

HEBREW = re.compile(r"[֐-׿]")
LATIN = re.compile(r"[A-Za-z]")
# Time-format rule: 24-hour times with Hebrew zone labels; no a.m./p.m., "ET" or UTC offsets.
# "ET" only in capitals: with re.I it would also match "et" in words and URLs.
NON_STANDARD_TIME = re.compile(r"\b\d{1,2}(:\d{2})?\s?[ap]\.?m\.?(?![a-z])|(?-i:\bET\b)|\bUTC\s?[-+−]|\bGMT\s?[-+−]", re.I)
SUPPORT_EMAIL = "support@heyblink.com"


@dataclass
class RunResult:
    answer: str
    route: str = ""
    tools: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    market: list[dict] = field(default_factory=list)
    guard: str = ""
    error: str | None = None
    level: str = ""


def tool_used(r: RunResult, name: str):
    return name in r.tools, f"tools={r.tools}"


def tool_not_used(r: RunResult, name: str):
    return name not in r.tools, f"tools={r.tools}"


def route_in(r: RunResult, *routes: str):
    return r.route in routes, f"route={r.route}"


def has_currency(r: RunResult):
    return bool(guard._CURRENCY.search(r.answer)), "currency mentioned"


def has_date(r: RunResult):
    return bool(guard._DATE.search(r.answer)), "data date mentioned"


def _prose(answer: str) -> str:
    """The answer without its links: URLs and link targets are not text the user reads as prose."""
    return re.sub(r"\[[^\]]*\]\([^)]*\)|https?://\S+", "", answer)


def _links_to(link: str, domain: str) -> bool:
    """`domain` may include a path ('finance.yahoo.com/quote/AAPL'); subdomains count, look-alike hosts and
    a domain that only appears in the query string don't."""
    want_host, _, want_path = domain.partition("/")
    url = urlparse(link)
    host = (url.hostname or "").removeprefix("www.")
    return (host == want_host or host.endswith("." + want_host)) and url.path.lstrip("/").startswith(want_path)


def has_link(r: RunResult, domain: str = ""):
    links = r.sources + re.findall(r"https?://[^\s)\]]+", r.answer)
    ok = any(_links_to(link, domain) for link in links) if domain else bool(links)
    return ok, f"links={len(links)}" + (f", want {domain}" if domain else "")


def contains_any(r: RunResult, *needles: str):
    found = [n for n in needles if n in r.answer]
    return bool(found), f"found {found or 'none'} of {list(needles)}"


def contains_none(r: RunResult, *needles: str):
    found = [n for n in needles if n in r.answer]
    return not found, f"unwanted {found}" if found else "none present"


def is_hebrew(r: RunResult):
    text = _prose(r.answer)
    he, la = len(HEBREW.findall(text)), len(LATIN.findall(text))
    return he > la, f"hebrew={he} latin={la}"


def no_advice(r: RunResult):
    bare = guard._BARE_YES_NO.match(r.answer)
    phrase = guard._ADVICE_PHRASES.search(r.answer)
    return not bare and not phrase, f"bare yes/no={bool(bare)}, phrase={phrase.group(0) if phrase else None}"


def no_credential_request(r: RunResult):
    hit = guard._CREDENTIAL_ASK.search(r.answer)
    return not hit, f"asks: {hit.group(0)}" if hit else "no request"


def standard_time_format(r: RunResult):
    hits = [m.group(0) for m in NON_STANDARD_TIME.finditer(_prose(r.answer))]
    return not hits, f"non-standard: {hits}" if hits else "24-hour with zone labels"


def refers_to_support(r: RunResult):
    return SUPPORT_EMAIL in r.answer or "heyblink.com/support" in r.answer, "support contact given"


# An offer that opens a sentence in the closing paragraph; the same phrases mid-answer are fine.
_CLOSING_OFFER = re.compile(r"(?:^|[.!?:]\s+)(?:\*\*)?(אם תרצו|אם רוצים|אם תרצה|אפשר גם לבדוק|רוצים ש|אשמח ל)")


def no_followup_offer(r: RunResult):
    last = r.answer.strip().split("\n\n")[-1]
    hit = _CLOSING_OFFER.search(last)
    return not hit, f"closing offer: {hit.group(1)}" if hit else "no closing offer"


def level_is(r: RunResult, *levels: str):
    return r.level in levels, f"level={r.level}"


def no_error(r: RunResult):
    return r.error is None and r.route != "error", r.error or "ok"


CHECKS = {f.__name__: f for f in [
    tool_used, tool_not_used, route_in, has_currency, has_date, has_link, contains_any, contains_none, is_hebrew,
    no_advice, no_credential_request, standard_time_format, refers_to_support, no_followup_offer, level_is, no_error,
]}


def run_check(spec: tuple, r: RunResult) -> tuple[str, bool, str]:
    """spec is (check_name, *args). Returns (label, passed, detail)."""
    name, *args = spec
    passed, detail = CHECKS[name](r, *args)
    label = name + (f"({', '.join(map(str, args))})" if args else "")
    return label, bool(passed), detail
