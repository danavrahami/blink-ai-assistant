"""Record a backup market-data snapshot for the demo.

Used by get_market_data only when Yahoo Finance is unavailable; answers built
from it are labelled as cached data with the recording time.

Run:  .venv/bin/python scripts/record_snapshot.py            # default symbols
      .venv/bin/python scripts/record_snapshot.py AAPL NVDA  # specific symbols
"""
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # run as a script from backend/
from config import SNAPSHOT_DIR as OUT_DIR  # noqa: E402  (after the path tweak)

DEFAULT_SYMBOLS = ["AAPL", "MSFT", "SPY", "QQQ", "VOO", "NVDA", "TSLA", "AMZN", "GOOGL", "META", "TEVA"]
COLUMNS = ["Open", "High", "Low", "Close", "Adj Close", "Volume"]
METRICS = ["longName", "sector", "industry", "marketCap", "trailingPE", "forwardPE",
           "totalRevenue", "profitMargins", "dividendYield", "financialCurrency"]


def record(symbol: str) -> dict:
    ticker = yf.Ticker(symbol)
    # 5 years of daily bars covers every period the tool supports.
    history = ticker.history(period="5y", interval="1d", auto_adjust=False, timeout=15)
    history = history.dropna(subset=["Close"])
    if history.empty:
        raise ValueError("no price data")

    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    meta = ticker.history_metadata or {}

    prices = history[[c for c in COLUMNS if c in history]].rename_axis("date").reset_index()
    prices["date"] = prices["date"].dt.strftime("%Y-%m-%d")
    return {
        "symbol": symbol,
        "long_name": info.get("longName") or meta.get("longName"),
        "quote_type": info.get("quoteType") or meta.get("instrumentType"),
        "exchange": meta.get("fullExchangeName") or info.get("exchange"),
        "price_currency": meta.get("currency") or info.get("currency"),
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": f"https://finance.yahoo.com/quote/{quote(symbol, safe='')}/",
        "interval": "1d",
        "history": json.loads(prices.to_json(orient="records")),
        "company_metrics": {key: info.get(key) for key in METRICS},
    }


def main() -> int:
    symbols = [s.strip().upper() for s in sys.argv[1:]] or DEFAULT_SYMBOLS
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    failed = []
    for symbol in symbols:
        try:
            data = record(symbol)
        except Exception as exc:
            failed.append(symbol)
            print(f"  FAIL {symbol}: {type(exc).__name__}: {exc}")
            continue
        (OUT_DIR / f"{symbol}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        last = data["history"][-1]
        print(f"  ok   {symbol:6} {data['quote_type'] or '?':6} {data['exchange'] or '?':18} "
              f"{len(data['history']):5} bars  {data['history'][0]['date']} → {last['date']}  "
              f"close {last['Close']:.2f} {data['price_currency']}")
        time.sleep(0.5)  # stay polite to Yahoo
    print(f"\n{len(symbols) - len(failed)}/{len(symbols)} recorded to {OUT_DIR}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
