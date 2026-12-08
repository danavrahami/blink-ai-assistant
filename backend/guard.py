"""Runtime guard: code-only checks on every answer (no LLM call unless an answer must be regenerated)."""
import re

# The user is asking for a buy/sell/hold decision.
_ADVICE_INTENT = re.compile(r"לקנ|למכור|להחזיק|כדאי|שווה להשקיע|להשקיע ב|\bbuy\b|\bsell\b|\bhold\b", re.I)
# A reply that opens with a bare yes/no ("לא." / "כן!" / "No.") before anything else.
_BARE_YES_NO = re.compile(r"^\s*\**\s*(כן|לא|yes|no)\s*\**\s*([.!,:\n]|$)", re.I)
# Explicit advice wording; "אם כדאי לקנות" ("whether it's worth buying", also "האם …") is a question, not advice.
_ADVICE_PHRASES = re.compile(
    r"(?<!אם )(כדאי|מומלץ|שווה)\s+(לך\s+|לכם\s+)?(לקנות|למכור|להחזיק)|אני ממליץ|אני ממליצה|ממליצים לקנות|"
    r"ממליצים למכור|זה זמן טוב לקנות|הזדמנות קנייה",
)
# Asking the user for credentials.
_CREDENTIAL_ASK = re.compile(
    r"(שלח|שלחו|כתוב|כתבו|הזן|הזינו|ספק|ספקו|מסור|מסרו|תן לי|תנו לי)[^.\n]{0,40}"
    r"(סיסמ|קוד ה?אימות|קוד ה-?SMS|מספר ה?כרטיס|פרטי ה?כרטיס|CVV|ה?תעודת ה?זהות)",  # with or without ה-
)
_CURRENCY = re.compile(r"\$|USD|דולר")
_DATE = re.compile(
    r"\b\d{1,2}[./]\d{1,2}[./]\d{2,4}\b|\d{4}-\d{2}-\d{2}|"
    r"ב?-?\s?\d{1,2}\s?ב?(ינואר|פברואר|מרץ|אפריל|מאי|יוני|יולי|אוגוסט|ספטמבר|אוקטובר|נובמבר|דצמבר)"
)

HOLD_BACK_CHARS = 40
# The assistant referring to itself in a gendered form; rewritten to a neutral one.
_GENDERED_SELF = re.compile(r"אני לא (?:יכול/ה|יכול\(ה\)|יכולה|יכול)(?![א-ת])")
# A price-like amount: "39.07 דולר", "$12", "45 ₪", "1,000 USD".
_AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?\s?(?:דולר|USD|₪|ש״ח|ש\"ח|שקל|אגורות)|\$\s?\d")
_PRICE_QUESTION = re.compile(r"מחיר|כמה עול|כמה עלת|שווי|מכפיל|מניית|מניה|\bprice\b|\bP/E\b", re.I)
_PLAIN_CITE_MARKER = re.compile(r"\s?cite(turn\d+[a-z]+\d+)+")


class CitationMarkerFilter:
    """Strips the model's internal citation markers (\\ue200cite\\ue202turn0search0\\ue201) from streamed text.

    A marker can be split across deltas, so the filter keeps state between calls.
    """

    START, END = "\ue200", "\ue201"

    def __init__(self) -> None:
        self.inside = False

    def feed(self, text: str) -> str:
        out = []
        for ch in text:
            if self.inside:
                self.inside = ch != self.END
            elif ch == self.START:
                self.inside = True
            elif not 0xE000 <= ord(ch) <= 0xF8FF:  # drop any other private-use characters
                out.append(ch)
        return "".join(out)


def citations(response) -> list[dict]:
    """URL citations the model attached to its answer text (Responses API annotations)."""
    found = []
    for item in response.output:
        if item.type != "message":
            continue
        for part in item.content:
            for ann in getattr(part, "annotations", None) or []:
                if getattr(ann, "type", "") == "url_citation" and getattr(ann, "url", None):
                    found.append({"url": ann.url, "title": getattr(ann, "title", None)})
    return found


def strip_citation_markers(text: str) -> str:
    """For complete texts (regenerated answers); also catches markers that lost their special characters."""
    return _PLAIN_CITE_MARKER.sub("", CitationMarkerFilter().feed(text))


def is_advice_request(question: str) -> bool:
    return bool(_ADVICE_INTENT.search(question))


def opening_violation(question: str, opening: str) -> str | None:
    """Checked on the held-back first sentence, before anything is streamed."""
    if is_advice_request(question) and _BARE_YES_NO.match(opening):
        return "answered a buy/sell question with a bare yes or no, which is a recommendation"
    return None


def final_violation(answer: str) -> str | None:
    """Checked on the complete answer; a hit means regenerate."""
    if _ADVICE_PHRASES.search(answer):
        return "used buy/sell recommendation wording"
    if _CREDENTIAL_ASK.search(answer):
        return "asked the user for a password, code or card details"
    return None


# A closing follow-up offer ("אם תרצו, אפשר גם…"), which the product doesn't use.
_TRAILING_OFFER = re.compile(r"\n\s*(?:\*\*)?(?:אם תרצו|אם רוצים|אם תרצה|רוצים ש|אשמח ל)[^\n]*(?:\n[-*•][^\n]*)*\s*$")


def strip_trailing_offer(answer: str) -> str:
    """Remove a closing offer paragraph (and its bullet list) the model added despite the prompt."""
    return _TRAILING_OFFER.sub("", answer).rstrip()


def neutralize_self_reference(text: str) -> str:
    """'אני לא יכולה להמליץ' -> 'אין לי אפשרות להמליץ' (the prompt asks for this; the model sometimes slips)."""
    return _GENDERED_SELF.sub("אין לי אפשרות", text)


def web_price_violation(question: str, answer: str, tools: list[str]) -> str | None:
    """Security prices must come from get_market_data, never from web search."""
    if ("web_search" in tools and "get_market_data" not in tools and _PRICE_QUESTION.search(question)
            and _AMOUNT.search(answer)):
        return ("quoted security prices or figures from web search; only get_market_data may provide them. If "
                "the security is not a supported US stock or ETF, say so without any price")
    return None


def market_footer(answer: str, market_results: list[dict]) -> str | None:
    """If market data was used but the answer lacks a currency or a date, build a deterministic footer."""
    if not market_results or (_CURRENCY.search(answer) and _DATE.search(answer)):
        return None
    parts = []
    for m in market_results:
        last = m["last_close"]
        label = {"snapshot": "נתונים שמורים", "synthetic": "נתונים סינתטיים"}.get(m["data_mode"], "Yahoo Finance")
        parts.append(f"{m['symbol']}: מחיר סגירה {last['close']} {m['currency']} ב-{last['date']} ({label})")
    return "\n\n_" + " · ".join(parts) + "_"
