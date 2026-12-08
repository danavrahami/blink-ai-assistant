"""get_market_data without the network: symbol rules, calculations and the fallback order."""
import pytest

from tools import market
from tools.market import MarketDataError, get_market_data


@pytest.fixture(autouse=True)
def clear_cache():
    market._cache.clear()
    yield
    market._cache.clear()


@pytest.fixture
def yahoo_down(monkeypatch):
    def fail(symbol, period):
        raise MarketDataError("provider_error", "Yahoo Finance error: ConnectionError")
    monkeypatch.setattr(market, "_from_live", fail)


@pytest.mark.parametrize("symbol", ["TEVA.TA", "BTC-USD", "EURUSD=X", "^GSPC", "VOD.L"])
def test_non_us_symbols_are_rejected_before_any_network_call(symbol, monkeypatch):
    monkeypatch.setattr(market, "_from_live", lambda *a: pytest.fail("must not call Yahoo"))
    with pytest.raises(MarketDataError) as err:
        get_market_data(symbol, "1mo")
    assert err.value.code == "unsupported_symbol"


def test_invalid_symbol():
    with pytest.raises(MarketDataError) as err:
        get_market_data("not a ticker!", "1mo")
    assert err.value.code == "invalid_symbol"


def test_share_class_and_case_are_normalized():
    assert market.normalize_symbol(" brk.b ") == "BRK-B"
    assert market.normalize_symbol("aapl") == "AAPL"


def test_synthetic_symbol_summary_is_calculated_in_code():
    result = get_market_data("DEMOA", "1mo")
    m = result["model"]
    assert result["data_mode"] == "synthetic"
    assert (m["first_close"]["close"], m["last_close"]["close"]) == (100, 105)
    assert (m["change"], m["change_pct"]) == (5, 5.0)
    assert "SYNTHETIC" in m["data_mode_note"]
    assert m["source"] is None


def test_yahoo_down_falls_back_to_recorded_snapshot(yahoo_down):
    result = get_market_data("AAPL", "1mo")
    m = result["model"]
    assert result["data_mode"] == "snapshot"
    assert m["currency"] == "USD"
    assert "cached_as_of_utc" in m and "not live" in m["data_mode_note"]
    assert 15 <= m["trading_days"] <= 25  # one month of daily bars
    assert result["chart"]["points"][-1][0] == m["last_close"]["date"]


def test_yahoo_down_and_no_snapshot_reports_the_provider_error(yahoo_down):
    with pytest.raises(MarketDataError) as err:
        get_market_data("ZZZZ", "1mo")
    assert err.value.code == "provider_error"


def test_offline_mode_never_calls_yahoo(monkeypatch):
    monkeypatch.setattr(market, "settings", type("S", (), {"market_data_mode": "snapshot"})())
    monkeypatch.setattr(market, "_from_live", lambda *a: pytest.fail("must not call Yahoo in snapshot mode"))
    assert get_market_data("MSFT", "5d")["data_mode"] == "snapshot"


def test_second_call_is_served_from_cache(monkeypatch):
    calls = []

    def fake_live(symbol, period):
        calls.append(symbol)
        return market._from_snapshot(symbol, period) | {"data_mode": "live"}

    monkeypatch.setattr(market, "_from_live", fake_live)
    assert get_market_data("SPY", "1mo")["data_mode"] == "live"
    assert get_market_data("SPY", "1mo")["data_mode"] == "cache"
    assert calls == ["SPY"]


@pytest.mark.parametrize(("period", "low", "high"), [("5d", 5, 5), ("1mo", 18, 23), ("1y", 245, 256), ("5y", 1250, 1260)])
def test_snapshot_slices_each_period(period, low, high, yahoo_down):
    assert low <= get_market_data("MSFT", period)["model"]["trading_days"] <= high


def test_dual_listed_israeli_company_gets_listing_note(yahoo_down):
    assert "Tel Aviv" in get_market_data("TEVA", "1mo")["model"]["listing_note"]
    assert "listing_note" not in get_market_data("AAPL", "1mo")["model"]


def test_every_result_carries_identity_check_and_requirements(yahoo_down):
    m = get_market_data("NVDA", "1mo")["model"]
    assert "NVIDIA" in m["identity_check"]
    assert "currency" in m["answer_requirements"]
