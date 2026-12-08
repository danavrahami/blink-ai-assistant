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


def test_trailing_offer_is_removed():
    from guard import strip_trailing_offer as s
    answer = "המסחר נסגר ב-20:00 שעון ישראל."
    assert s(answer + "\n\nאם תרצו, אפשר גם לבדוק את שעת הפתיחה.") == answer
    assert s(answer + "\n\nאם רוצים, אפשר גם לפרט:\n- מתי זה בניו יורק\n- מה קורה ב-After-hours") == answer
    assert s(answer + "\n\n**אם תרצו**, אפשר להסביר עוד.") == answer
    assert s(answer) == answer
    # An offer-like phrase in the middle of the answer is left alone.
    middle = "אם רוצים לשמור על פיזור, קרן סל היא דרך אחת.\n\nזה לא ייעוץ."
    assert s(middle) == middle


def test_real_content_starting_with_you_can_also_is_kept():
    from guard import strip_trailing_offer as s
    answer = "הפקדה אפשרית בהעברה בנקאית.\n\nאפשר גם להפקיד בכרטיס אשראי, עד 3,000 דולר ביום."
    assert s(answer) == answer


def test_sources_with_tracking_parameters_are_shown_once():
    from agent import _dedupe
    urls = ["https://www.nyse.com/trade/hours-calendars?ecid=PSBING",
            "https://www.nyse.com/trade/hours-calendars?utm_source=openai",
            "https://www.nyse.com/trade/hours-calendars",
            "https://www.nasdaq.com/market-activity/stock-market-holiday-schedule"]
    assert len(_dedupe([{"url": u, "title": None} for u in urls])) == 2
