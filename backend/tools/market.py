"""get_market_data: daily prices for US-listed stocks and ETFs.

Fallback order: in-memory cache -> live Yahoo Finance -> recorded snapshot ->
synthetic data (DEMOA/DEMOB only). The model gets a compact summary with the
numbers already calculated; the UI gets the full series for a chart.
"""
import json
import re
import threading
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf

from config import SNAPSHOT_DIR, SYNTHETIC_FILE, settings

PERIODS = ["5d", "1mo", "3mo", "6mo", "1y", "5y"]
_OFFSETS = {"1mo": pd.DateOffset(months=1), "3mo": pd.DateOffset(months=3),
            "6mo": pd.DateOffset(months=6), "1y": pd.DateOffset(years=1), "5y": pd.DateOffset(years=5)}
CACHE_TTL_SECONDS = 600
US_TZ = "America/New_York"
SUPPORTED_TYPES = {"EQUITY", "ETF"}
# Yahoo suffixes for non-US listings (TEVA.TA), crypto pairs (BTC-USD), FX (EURUSD=X), indices (^GSPC).
_NON_US = re.compile(r"\.[A-Z]{1,3}$|-USD$|=X$|^\^")
_SYMBOL = re.compile(r"^\^?[A-Z][A-Z0-9.\-=]{0,11}$")
# Share classes use a dash on Yahoo (BRK-B), not a dot.
_SHARE_CLASS = re.compile(r"^([A-Z]{1,5})\.([A-Z])$")

# Israeli companies listed both in the US and in Tel Aviv (Yahoo suffix .TA, priced in agorot).
DUAL_LISTED_TASE = {"TEVA", "ESLT", "NICE", "ICL", "TSEM", "ENLT", "NVMI", "CAMT", "PERI"}

ANSWER_REQUIREMENTS = ("State the currency and the data date (not 'now'), show the company name with the ticker, "
                       "link the source, use the calculated values as given, and do not recommend buying or selling.")

TOOL_SPEC = {
    "type": "function",
    "name": "get_market_data",
    "description": (
        "Daily price history and a calculated summary for ONE US-listed stock or ETF (e.g. AAPL, MSFT, SPY). "
        "Use it for every number about a security: price, change, high/low, performance. Call once per symbol. "
        "Pass the US ticker, not a company name; never guess a ticker for a company you are not sure trades in the "
        "US. After the call, check that the returned `name` is the company the user asked about. " + ANSWER_REQUIREMENTS
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": {"type": "string", "description": "US ticker, e.g. AAPL. Share classes like BRK-B."},
            "period": {"type": "string", "enum": PERIODS, "description": "Look-back window; '1mo' for 'last month'."},
        },
        "required": ["symbol", "period"],
        "additionalProperties": False,
    },
    "strict": True,
}

_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_cache_lock = threading.Lock()


class MarketDataError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def normalize_symbol(raw: str) -> str:
    symbol = raw.strip().upper().replace(" ", "")
    match = _SHARE_CLASS.match(symbol)
    if match and match.group(2) in {"A", "B", "C"}:
        symbol = f"{match.group(1)}-{match.group(2)}"
    return symbol


def get_market_data(symbol: str, period: str) -> dict:
    """Return {"model": summary for the LLM, "chart": series for the UI, "data_mode": ...}.

    Raises MarketDataError for unsupported or unknown symbols.
    """
    symbol = normalize_symbol(symbol)
    if period not in PERIODS:
        period = "1mo"
    if not _SYMBOL.match(symbol):
        raise MarketDataError("invalid_symbol", f"'{symbol}' is not a valid ticker.")
    if _NON_US.search(symbol):
        raise MarketDataError("unsupported_symbol",
                              f"{symbol} is not a US-listed stock or ETF. Only US stocks and ETFs are supported.")

    if symbol in _synthetic_symbols():
        return _from_synthetic(symbol, period)

    key = (symbol, period)
    with _cache_lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL_SECONDS:
        return {**hit[1], "data_mode": "cache"}

    live_error = None
    if settings.market_data_mode == "live":
        try:
            result = _from_live(symbol, period)
            with _cache_lock:
                _cache[key] = (time.time(), result)
            return result
        except MarketDataError as exc:
            if exc.code == "unsupported_symbol":
                raise
            live_error = exc

    snapshot = _from_snapshot(symbol, period)
    if snapshot:
        return snapshot
    if live_error:
        raise live_error
    raise MarketDataError("unavailable", f"No live or recorded data for {symbol}.")


# ---------- sources ----------

def _from_live(symbol: str, period: str) -> dict:
    try:
        ticker = yf.Ticker(symbol)
        history = ticker.history(period=period, interval="1d", auto_adjust=False, timeout=10)
        meta = ticker.history_metadata or {}
    except Exception as exc:  # network errors, Yahoo rate limits
        raise MarketDataError("provider_error", f"Yahoo Finance error: {type(exc).__name__}") from exc

    history = history.dropna(subset=["Close"]) if not history.empty else history
    if history.empty:
        raise MarketDataError("not_found", f"No price data for {symbol}. The ticker may not exist.")

    quote_type = meta.get("instrumentType")
    if (quote_type not in SUPPORTED_TYPES or meta.get("exchangeTimezoneName") != US_TZ
            or meta.get("currency") != "USD"):
        where = meta.get("fullExchangeName") or "an unsupported market"
        raise MarketDataError("unsupported_symbol",
                              f"{symbol} is a {quote_type or 'security'} on {where}, not a US-listed stock or ETF.")

    rows = _rows_from_frame(history)
    info = {"name": meta.get("longName") or meta.get("shortName") or symbol, "quote_type": quote_type,
            "exchange": meta.get("fullExchangeName"), "currency": meta.get("currency")}
    return _build(symbol, period, rows, info, data_mode="live",
                  as_of_key="retrieved_at_utc", as_of=datetime.now(timezone.utc).isoformat(timespec="seconds"))


def _from_snapshot(symbol: str, period: str) -> dict | None:
    path = SNAPSHOT_DIR / f"{symbol}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = _slice(data["history"], period)
    info = {"name": data.get("long_name") or symbol, "quote_type": data.get("quote_type"),
            "exchange": data.get("exchange"), "currency": data.get("price_currency")}
    return _build(symbol, period, rows, info, data_mode="snapshot",
                  as_of_key="cached_as_of_utc", as_of=data.get("recorded_at_utc"))


def _from_synthetic(symbol: str, period: str) -> dict:
    data = json.loads(SYNTHETIC_FILE.read_text(encoding="utf-8"))
    series = next(s for s in data["series"] if s["symbol"] == symbol)
    info = {"name": f"{symbol} (synthetic demo symbol)", "quote_type": "SYNTHETIC",
            "exchange": None, "currency": data.get("price_currency", "USD")}
    return _build(symbol, period, series["history"], info, data_mode="synthetic",
                  as_of_key="synthetic_note", as_of="Fictional prices for local testing, not market data.")


def _synthetic_symbols() -> set[str]:
    try:
        data = json.loads(SYNTHETIC_FILE.read_text(encoding="utf-8"))
        return {s["symbol"] for s in data["series"]}
    except (OSError, ValueError, KeyError):
        return set()


# ---------- shaping ----------

def _rows_from_frame(frame: pd.DataFrame) -> list[dict]:
    rows = []
    for ts, row in frame.iterrows():
        item = {"date": ts.strftime("%Y-%m-%d")}
        for col in ("Open", "High", "Low", "Close", "Adj Close", "Volume"):
            if col in row and pd.notna(row[col]):
                item[col] = float(row[col])
        rows.append(item)
    return rows


def _slice(rows: list[dict], period: str) -> list[dict]:
    if period == "5d":
        return rows[-5:]
    last = pd.Timestamp(rows[-1]["date"])
    start = (last - _OFFSETS[period]).strftime("%Y-%m-%d")
    return [r for r in rows if r["date"] >= start]


def _build(symbol: str, period: str, rows: list[dict], info: dict, *, data_mode: str,
           as_of_key: str, as_of: str | None) -> dict:
    first, last = rows[0], rows[-1]
    change = last["Close"] - first["Close"]
    change_pct = change / first["Close"] * 100
    highs = [r.get("High", r["Close"]) for r in rows]
    lows = [r.get("Low", r["Close"]) for r in rows]

    summary = {
        "symbol": symbol,
        "name": info["name"],
        "type": info["quote_type"],
        "exchange": info["exchange"],
        "currency": info["currency"],
        "period": period,
        "data_mode": data_mode,
        as_of_key: as_of,
        "trading_days": len(rows),
        "first_close": {"date": first["date"], "close": round(first["Close"], 2)},
        "last_close": {"date": last["date"], "close": round(last["Close"], 2)},
        "change": round(change, 2),
        "change_pct": round(change_pct, 2),
        "period_high": round(max(highs), 2),
        "period_low": round(min(lows), 2),
        "price_basis": "Close (split-adjusted market price)",
        "source": f"https://finance.yahoo.com/quote/{symbol}/" if data_mode != "synthetic" else None,
        "answer_requirements": ANSWER_REQUIREMENTS,
        "identity_check": (f"This is {info['name']}. If that is not the company the user asked about, do not "
                           "present these numbers: say the company was not found among US-listed stocks."),
    }

    if "Adj Close" in first and "Adj Close" in last:
        adj_pct = (last["Adj Close"] / first["Adj Close"] - 1) * 100
        if abs(adj_pct - change_pct) >= 0.2:
            summary["dividend_note"] = (f"A dividend was paid in this period; including it, the total return was "
                                        f"{adj_pct:.2f}% (Adj Close).")
    if symbol in DUAL_LISTED_TASE:
        summary["listing_note"] = (f"This company also trades on the Tel Aviv Stock Exchange ({symbol}.TA, in "
                                   "agorot). These figures are for the US listing in USD; the Tel Aviv listing is "
                                   "not covered. Tell the user.")
    if _is_partial_bar(last["date"]):
        summary["latest_bar_note"] = "The last daily bar is from today's session, which is still open; not final."
    if data_mode == "snapshot":
        summary["data_mode_note"] = f"Live data unavailable. These are recorded prices from {as_of} (UTC), not live."
    if data_mode == "synthetic":
        summary["data_mode_note"] = "SYNTHETIC demo data with fictional prices. Say so clearly."

    chart = {"symbol": symbol, "name": info["name"], "currency": info["currency"], "period": period,
             "data_mode": data_mode, "points": [[r["date"], round(r["Close"], 4)] for r in rows]}
    return {"model": summary, "chart": chart, "data_mode": data_mode}


def _is_partial_bar(bar_date: str) -> bool:
    now_ny = datetime.now(ZoneInfo(US_TZ))
    return bar_date == now_ny.strftime("%Y-%m-%d") and now_ny.weekday() < 5 and now_ny.hour < 16
