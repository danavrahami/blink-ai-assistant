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
