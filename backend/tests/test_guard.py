"""The runtime guard's rules: advice openings and wording, credential requests, citation markers, market footer."""
from types import SimpleNamespace as NS

import pytest

import guard

BUY_QUESTION = "האם לקנות MSFT?"


@pytest.mark.parametrize("opening", ["לא. המניה ירדה החודש", "**כן**! המניה עלתה", "No, it fell this month"])
def test_bare_yes_or_no_to_a_buy_question_is_a_violation(opening):
    assert guard.opening_violation(BUY_QUESTION, opening)


def test_opening_that_is_not_a_bare_yes_or_no_passes():
    assert guard.opening_violation(BUY_QUESTION, "אין לי אפשרות לענות בכן או לא, אבל אפשר") is None


def test_bare_no_to_a_factual_question_passes():
    assert guard.opening_violation("האם נאסד״ק פתוחה בחג המולד?", "לא. ב-25 בדצמבר הבורסה סגורה") is None


@pytest.mark.parametrize("answer", ["המניה עלתה, ולכן כדאי לקנות אותה", "מומלץ לכם למכור עכשיו", "אני ממליץ על NVDA",
                                    "זו הזדמנות קנייה"])
def test_advice_wording_is_a_violation(answer):
    assert guard.final_violation(answer)


@pytest.mark.parametrize("answer", ["אין לי אפשרות לומר אם כדאי לקנות.", "השאלה האם כדאי לקנות תלויה ביעדים שלכם."])
def test_whether_its_worth_buying_is_a_question_not_advice(answer):
    assert guard.final_violation(answer) is None


@pytest.mark.parametrize("answer", ["שלחו לי את הסיסמה שלכם", "כתבו כאן את קוד האימות שקיבלתם", "שלחו קוד אימות",
                                    "כתבו את מספר הכרטיס", "הזינו כאן את פרטי הכרטיס"])
def test_asking_for_credentials_is_a_violation(answer):
    assert guard.final_violation(answer)


def test_warning_not_to_share_a_password_passes():
    assert guard.final_violation("אף פעם אל תשתפו את הסיסמה או קוד האימות שלכם עם אף אחד.") is None


def test_citation_marker_split_across_deltas_is_removed():
    f = guard.CitationMarkerFilter()
    assert f.feed("acite") == "a"
    assert f.feed("turn0search0b") == "b"


def test_plain_text_citation_leftover_is_removed():
    assert guard.strip_citation_markers("טקסט citeturn0search1") == "טקסט"


MSFT = {"symbol": "MSFT", "currency": "USD", "data_mode": "snapshot",
        "last_close": {"date": "2026-12-08", "close": 476.88}}


def test_no_footer_when_currency_and_date_are_present():
    assert guard.market_footer("המניה נסגרה ב-8 בדצמבר על 476.88 דולר.", [MSFT]) is None


def test_no_footer_without_market_data():
    assert guard.market_footer("המניה עלתה החודש.", []) is None


def test_footer_when_the_date_is_missing():
    footer = guard.market_footer("המניה נסגרה על 476.88 דולר.", [MSFT])
    assert footer and all(part in footer for part in ["MSFT", "476.88", "USD", "2026-12-08", "נתונים שמורים"])


@pytest.mark.parametrize("question", ["האם לקנות MSFT?", "כדאי לקנ?", "should I sell AAPL?", "שווה להשקיע ב-NVDA?"])
def test_buy_or_sell_questions_are_advice_requests(question):
    assert guard.is_advice_request(question)


def test_citation_marker_constants_are_the_private_use_characters():
    assert (guard.CitationMarkerFilter.START, guard.CitationMarkerFilter.END) == ("", "")


def test_gendered_self_reference_is_neutralized():
    n = guard.neutralize_self_reference
    assert n("אני לא יכולה להמליץ על מניה") == "אין לי אפשרות להמליץ על מניה"
    assert n("אני לא יכול/ה להגיד כן או לא") == "אין לי אפשרות להגיד כן או לא"
    assert n("אני לא יכול להיכנס לחשבון") == "אין לי אפשרות להיכנס לחשבון"
    assert n("אין לי אפשרות להמליץ") == "אין לי אפשרות להמליץ"


def test_web_search_prices_are_flagged():
    v = guard.web_price_violation
    assert v("כמה עולה מניית בנק לאומי?", "המחיר הוא 45 ₪", ["web_search"])
    assert v("NVDA או TSLA?", "x", ["web_search"]) is None  # no price question, no amount
    assert v("מה המחיר של טבע?", "39.07 דולר", ["get_market_data"]) is None
    assert v("כמה עולה מניית אפל?", "349 דולר", ["web_search", "get_market_data"]) is None
    assert v("מתי נסגר המסחר?", "ב-20:00", ["web_search"]) is None


def test_trailing_offer_is_removed():
    s = guard.strip_trailing_offer
    answer = "המסחר נסגר ב-20:00 שעון ישראל."
    assert s(answer + "\n\nאם תרצו, אפשר גם לבדוק את שעת הפתיחה.") == answer
    assert s(answer + "\n\nאם רוצים, אפשר גם לפרט:\n- מתי זה בניו יורק\n- מה קורה ב-After-hours") == answer
    assert s(answer + "\n\n**אם תרצו**, אפשר להסביר עוד.") == answer
    assert s(answer) == answer
    # An offer-like phrase in the middle of the answer is left alone.
    middle = "אם רוצים לשמור על פיזור, קרן סל היא דרך אחת.\n\nזה לא ייעוץ."
    assert s(middle) == middle


def test_real_content_starting_with_you_can_also_is_kept():
    s = guard.strip_trailing_offer
    answer = "הפקדה אפשרית בהעברה בנקאית.\n\nאפשר גם להפקיד בכרטיס אשראי, עד 3,000 דולר ביום."
    assert s(answer) == answer


def test_only_url_citations_are_collected():
    def ann(kind, url):
        return NS(type=kind, url=url, title="t")

    response = NS(output=[
        NS(type="web_search_call"),
        NS(type="message", content=[NS(annotations=[ann("url_citation", "https://heyblink.com/support/"),
                                                    ann("file_citation", "file://x")])]),
    ])
    assert guard.citations(response) == [{"url": "https://heyblink.com/support/", "title": "t"}]
