"""Yahoo daily-history import, validation, cache reuse, and outage fallback."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import math

from models.market_history import (
    CACHE_SECONDS,
    MARKET_TZ,
    HistoricalDataError,
    HistoricalProviderUnavailable,
    find_cached_historical_dataset,
    get_historical_dataset,
    get_latest_historical_dataset,
    get_latest_overlapping_historical_dataset,
    normalize_daily_candles,
    save_historical_dataset,
    validate_history_range,
)
from models.market_indicators import calculate_indicators_batch


def _frame_rows(frame):
    rows = []
    for index, row in frame.iterrows():
        value = index.to_pydatetime() if hasattr(index, "to_pydatetime") else index
        if isinstance(value, datetime):
            local = value.replace(tzinfo=MARKET_TZ) if value.tzinfo is None else value.astimezone(MARKET_TZ)
        elif isinstance(value, date):
            local = datetime.combine(value, time.min, MARKET_TZ)
        else:
            raise HistoricalDataError("Yahoo returned an unrecognized daily timestamp.")

        def column(name, default=None):
            item = row.get(name, default)
            if item is None:
                return default
            try:
                if math.isnan(float(item)):
                    return default
            except (TypeError, ValueError, OverflowError):
                pass
            return item

        rows.append({
            "candle_date": local.date().isoformat(),
            "source_timestamp": int(local.timestamp()),
            "open": column("Open"),
            "high": column("High"),
            "low": column("Low"),
            "close": column("Close"),
            "adjusted_close": column("Adj Close"),
            "volume": column("Volume"),
            "dividends": column("Dividends", 0),
            "stock_splits": column("Stock Splits", 0),
        })
    return rows


def download_yahoo_daily_history(symbol, start_date, end_date):
    """Fetch one daily OHLCV range on the backend; no provider request is made at import time."""
    try:
        import yfinance as yf

        frame = yf.Ticker(symbol).history(
            start=start_date.isoformat(),
            end=(end_date + timedelta(days=1)).isoformat(),
            interval="1d",
            auto_adjust=False,
            actions=True,
            repair=False,
            timeout=15,
        )
        return _frame_rows(frame), str(getattr(yf, "__version__", "unknown"))
    except HistoricalDataError:
        raise
    except Exception:
        raise HistoricalProviderUnavailable("Yahoo historical data is temporarily unavailable.") from None


def _with_indicators(payload):
    dataset = payload["dataset"]
    calculated = calculate_indicators_batch(payload["candles"])
    return {
        **payload,
        "source": dataset["source"],
        "timeframe": dataset["timeframe"],
        "indicators": calculated,
    }


def get_historical_data(symbol, dataset_id=None, db_path=None):
    payload = (
        get_historical_dataset(dataset_id, db_path)
        if dataset_id
        else get_latest_historical_dataset(symbol, db_path=db_path)
    )
    if payload is None:
        return {
            "symbol": symbol.upper(),
            "source": "Yahoo Finance historical daily data",
            "timeframe": "1d",
            "dataset": None,
            "candles": [],
            "indicators": calculate_indicators_batch([]),
            "cache_hit": True,
            "stale": False,
            "warning": None,
        }
    return {
        **_with_indicators(payload),
        "cache_hit": True,
        "stale": False,
        "warning": None,
    }


def load_historical_data(
    symbol,
    start_date=None,
    end_date=None,
    refresh=False,
    db_path=None,
    now=None,
    downloader=None,
):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    local_today = now.astimezone(MARKET_TZ).date()
    symbol, start, end = validate_history_range(
        symbol, start_date, end_date, today=local_today
    )
    cached = find_cached_historical_dataset(
        symbol,
        start,
        end,
        fresh_after=now - timedelta(seconds=CACHE_SECONDS),
        db_path=db_path,
    )
    if cached is not None and not refresh:
        return {
            **_with_indicators(cached),
            "cache_hit": True,
            "stale": False,
            "warning": None,
        }

    previous = get_latest_historical_dataset(
        symbol, start_date=start, end_date=end, db_path=db_path
    )
    if previous is None:
        previous = get_latest_overlapping_historical_dataset(
            symbol, start, end, db_path=db_path
        )

    try:
        fetch = downloader or download_yahoo_daily_history
        downloaded = fetch(symbol, start, end)
        if isinstance(downloaded, tuple) and len(downloaded) == 2:
            raw_rows, version = downloaded
        else:
            raw_rows, version = downloaded, "unknown"
        candles = normalize_daily_candles(symbol, raw_rows, start, end)
        if not candles:
            raise HistoricalProviderUnavailable("Yahoo returned no daily candles for this date range.")
        dataset_id = save_historical_dataset(
            symbol,
            start,
            end,
            candles,
            fetched_at=now,
            yfinance_version=version,
            db_path=db_path,
        )
        payload = get_historical_dataset(dataset_id, db_path)
        return {
            **_with_indicators(payload),
            "cache_hit": False,
            "stale": False,
            "warning": None,
        }
    except (HistoricalProviderUnavailable, HistoricalDataError, TimeoutError, OSError):
        if previous is not None:
            return {
                **_with_indicators(previous),
                "cache_hit": True,
                "stale": True,
                "warning": "Yahoo could not refresh this range; showing previously saved Yahoo candles.",
            }
        raise HistoricalProviderUnavailable(
            "Yahoo historical data is unavailable and no saved candles cover this range. Try again later."
        ) from None

