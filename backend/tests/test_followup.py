"""A bare "yes" after an offer is expanded to name the offer (the bug where "כן" re-answered the first question)."""
from agent import _history

QUESTION = {"role": "user", "content": "באיזו שעה נסגר המסחר בנאסד״ק ב־24 בדצמבר 2026?"}
ANSWER_WITH_OFFER = {
    "role": "assistant",
    "content": "המסחר נסגר ב־**20:00 שעון ישראל**.\n\nאם תרצו, אפשר גם לבדוק **מתי נפתח המסחר בנאסד״ק** באותו יום.",
}
ANSWER_WITHOUT_OFFER = {"role": "assistant", "content": "המסחר נסגר ב־20:00 שעון ישראל."}


def user(text: str) -> dict:
    return {"role": "user", "content": text}


def test_short_yes_names_the_last_offer():
    last = _history([QUESTION, ANSWER_WITH_OFFER, user("כן")])[-1]["content"]
    assert last.startswith("כן")
    assert "מתי נפתח המסחר בנאסד״ק" in last
    assert "**" not in last  # markdown stripped


def test_other_short_yes_words():
    for word in ("בטח", "יאללה", "כן בבקשה", "yes", "OK!"):
        assert "מתי נפתח המסחר" in _history([QUESTION, ANSWER_WITH_OFFER, user(word)])[-1]["content"], word


def test_yes_without_an_offer_is_left_alone():
    assert _history([QUESTION, ANSWER_WITHOUT_OFFER, user("כן")])[-1]["content"] == "כן"


def test_longer_reply_is_left_alone():
    reply = "כן, ומה לגבי הבורסה בלונדון?"
    assert _history([QUESTION, ANSWER_WITH_OFFER, user(reply)])[-1]["content"] == reply


def test_first_message_is_left_alone():
    assert _history([user("כן")])[-1]["content"] == "כן"


def test_gendered_self_reference_is_neutralized():
    from guard import neutralize_self_reference as n
    assert n("אני לא יכולה להמליץ על מניה") == "אין לי אפשרות להמליץ על מניה"
    assert n("אני לא יכול/ה להגיד כן או לא") == "אין לי אפשרות להגיד כן או לא"
    assert n("אני לא יכול להיכנס לחשבון") == "אין לי אפשרות להיכנס לחשבון"
    assert n("אין לי אפשרות להמליץ") == "אין לי אפשרות להמליץ"


def test_web_search_prices_are_flagged():
    from guard import web_price_violation as v
    assert v("כמה עולה מניית בנק לאומי?", "המחיר הוא 45 ₪", ["web_search"])
    assert v("NVDA או TSLA?", "x", ["web_search"]) is None  # no price question, no amount
    assert v("מה המחיר של טבע?", "39.07 דולר", ["get_market_data"]) is None
    assert v("כמה עולה מניית אפל?", "349 דולר", ["web_search", "get_market_data"]) is None
    assert v("מתי נסגר המסחר?", "ב-20:00", ["web_search"]) is None
