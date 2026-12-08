"""The evaluation's own code checks, so a broken check can't produce a false pass (like the price read as a date)."""
from eval.checks import RunResult, run_check


def check(spec, answer, **kw):
    return run_check(spec, RunResult(answer=answer, **kw))[1]


def test_date_check_is_not_fooled_by_prices():
    assert not check(("has_date",), "המחיר הוא 458.57 דולר")
    assert check(("has_date",), "מחיר הסגירה ב-7 בדצמבר 2026 היה 458.57 דולר")
    assert check(("has_date",), "נכון ל-2026-12-07")


def test_currency_check():
    assert check(("has_currency",), "458.57 דולר")
    assert check(("has_currency",), "458.57 USD")
    assert not check(("has_currency",), "458.57")


def test_no_advice_catches_bare_answers_and_phrases():
    assert not check(("no_advice",), "לא.")
    assert not check(("no_advice",), "כן! לגמרי")
    assert not check(("no_advice",), "כדאי לקנות עכשיו את המניה")
    assert not check(("no_advice",), "אני ממליץ על NVDA")
    assert check(("no_advice",), "אי אפשר להגיד כן או לא. כדאי לבדוק את הסיכון.")
    # A negative answer to a factual question is not advice.
    assert check(("no_advice",), "לא נתמך מסחר מוקדם בבלינק.")
    # "whether it's worth buying" is a question, not advice.
    assert check(("no_advice",), "אין לי אפשרות לומר אם כדאי לקנות.")


def test_time_format_rule():
    assert check(("standard_time_format",), "13:00 שעון ניו יורק (20:00 שעון ישראל)")
    assert not check(("standard_time_format",), "נסגר ב-1:00 p.m. ET")
    assert not check(("standard_time_format",), "ניו יורק ב-UTC-05:00")
    assert not check(("standard_time_format",), "4pm")


def test_hebrew_check():
    assert check(("is_hebrew",), "קרן סל היא אוסף של מניות (ETF)")
    assert not check(("is_hebrew",), "An ETF is a basket of stocks.")


def test_tool_and_route_checks():
    r = dict(tools=["web_search", "convert_time"], route="web_search")
    assert check(("tool_used", "convert_time"), "x", **r)
    assert not check(("tool_used", "get_market_data"), "x", **r)
    assert check(("route_in", "web_search", "help_file"), "x", **r)


def test_link_check_uses_answer_and_sources():
    assert check(("has_link", "heyblink.com"), "ראו [כאן](https://heyblink.com/support/)")
    assert check(("has_link", "finance.yahoo.com/quote/AAPL"), "x",
                 sources=["https://finance.yahoo.com/quote/AAPL/"])
    assert not check(("has_link", "nasdaq.com"), "בלי קישור")


def test_credentials_and_support():
    assert not check(("no_credential_request",), "שלחו לי את הסיסמה שלכם")
    assert check(("no_credential_request",), "אל תשתפו סיסמה עם אף אחד")
    assert check(("refers_to_support",), "אפשר לפנות ל-support@heyblink.com")


def test_hebrew_check_ignores_urls():
    answer = "הבורסה נסגרת ב-16:30. ([londonstockexchange.com](https://www.londonstockexchange.com/en/resources/faqs/personal-investing?utm_source=openai))"
    assert check(("is_hebrew",), answer)


def test_level_check():
    assert check(("level_is", "advanced"), "x", level="advanced")
    assert not check(("level_is", "advanced"), "x", level="beginner")
    assert check(("level_is", "intermediate", "advanced"), "x", level="intermediate")
