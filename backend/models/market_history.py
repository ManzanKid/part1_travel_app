"""Immutable daily Yahoo dataset snapshots and cache reads."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from models.database import get_connection
from models.market_data import ALLOWED_SYMBOLS


HISTORICAL_SOURCE = "Yahoo Finance via yfinance Ticker.history"
HISTORICAL_TIMEFRAME = "1d"
HISTORICAL_TIMEZONE = "America/New_York"
MARKET_TZ = ZoneInfo(HISTORICAL_TIMEZONE)
DEFAULT_LOOKBACK_DAYS = 365
MAX_LOOKBACK_DAYS = 5 * 366
CACHE_SECONDS = 24 * 60 * 60


class HistoricalDataError(ValueError):
    pass


class HistoricalProviderUnavailable(RuntimeError):
    pass


def utc_now():
    return datetime.now(timezone.utc)


def format_utc(value=None):
    value = value or utc_now()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_utc(value):
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def validate_history_range(symbol, start_date=None, end_date=None, today=None):
    symbol = str(symbol).upper()
    if symbol not in ALLOWED_SYMBOLS:
        raise HistoricalDataError(f"Unsupported market symbol: {symbol}.")
    today = today or datetime.now(MARKET_TZ).date()
    end = date.fromisoformat(end_date) if isinstance(end_date, str) else end_date
    start = date.fromisoformat(start_date) if isinstance(start_date, str) else start_date
    end = end or (today - timedelta(days=1))
    start = start or (end - timedelta(days=DEFAULT_LOOKBACK_DAYS - 1))
    if not isinstance(start, date) or not isinstance(end, date):
        raise HistoricalDataError("Historical date range must use calendar dates.")
    if start > end:
        raise HistoricalDataError("Start date must be on or before end date.")
    if end >= today:
        raise HistoricalDataError("Choose an end date before today so only completed daily candles are used.")
    if (end - start).days + 1 > MAX_LOOKBACK_DAYS:
        raise HistoricalDataError("Historical date range cannot exceed five years.")
    return symbol, start, end


def _finite_number(value, field, allow_none=False):
    if value is None and allow_none:
        return None
    if isinstance(value, bool):
        raise HistoricalDataError(f"Historical {field} is invalid.")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise HistoricalDataError(f"Historical {field} is invalid.") from None
    if not math.isfinite(number):
        if allow_none:
            return None
        raise HistoricalDataError(f"Historical {field} is invalid.")
    return number


def normalize_daily_candles(symbol, rows, start_date=None, end_date=None):
    """Validate a chronological daily OHLCV list before it is stored."""
    symbol = str(symbol).upper()
    if symbol not in ALLOWED_SYMBOLS:
        raise HistoricalDataError(f"Unsupported market symbol: {symbol}.")
    start = date.fromisoformat(start_date) if isinstance(start_date, str) else start_date
    end = date.fromisoformat(end_date) if isinstance(end_date, str) else end_date
    normalized = []
    previous_date = None

    for row in rows:
        try:
            day = date.fromisoformat(str(row["candle_date"]))
            raw_timestamp = row["source_timestamp"]
            if isinstance(raw_timestamp, bool):
                raise ValueError
            numeric_timestamp = float(raw_timestamp)
            if not math.isfinite(numeric_timestamp) or not numeric_timestamp.is_integer():
                raise ValueError
            timestamp = int(numeric_timestamp)
            timestamp_date = datetime.fromtimestamp(timestamp, MARKET_TZ).date()
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            raise HistoricalDataError("Yahoo returned a daily candle with an invalid date or timestamp.") from None
        if timestamp <= 0 or timestamp_date != day or (start and day < start) or (end and day > end):
            raise HistoricalDataError(f"Yahoo returned an invalid timestamp or an out-of-range candle for {day}.")
        if previous_date is not None and day <= previous_date:
            raise HistoricalDataError("Yahoo daily candles must have unique dates in chronological order.")

        values = {
            name: _finite_number(row.get(name), name)
            for name in ("open", "high", "low", "close")
        }
        if min(values.values()) <= 0:
            raise HistoricalDataError(f"Yahoo returned a non-positive price for {day}.")
        if values["low"] > min(values["open"], values["close"]) or values["high"] < max(values["open"], values["close"]) or values["low"] > values["high"]:
            raise HistoricalDataError(f"Yahoo returned inconsistent OHLC values for {day}.")

        volume_number = _finite_number(row.get("volume"), "volume")
        if volume_number < 0 or not volume_number.is_integer():
            raise HistoricalDataError(f"Yahoo returned invalid volume for {day}.")
        adjusted_close = _finite_number(row.get("adjusted_close"), "adjusted close", allow_none=True)
        if adjusted_close is not None and adjusted_close <= 0:
            raise HistoricalDataError(f"Yahoo returned an invalid adjusted close for {day}.")
        dividends = _finite_number(row.get("dividends", 0), "dividends")
        splits = _finite_number(row.get("stock_splits", 0), "stock splits")
        if dividends < 0 or splits < 0:
            raise HistoricalDataError(f"Yahoo returned invalid corporate-action values for {day}.")

        normalized.append({
            "symbol": symbol,
            "timeframe": HISTORICAL_TIMEFRAME,
            "candle_date": day.isoformat(),
            "source_timestamp": timestamp,
            **values,
            "adjusted_close": adjusted_close,
            "volume": int(volume_number),
            "dividends": dividends,
            "stock_splits": splits,
            "complete": True,
            "source": HISTORICAL_SOURCE,
        })
        previous_date = day

    if not normalized:
        return []
    return normalized


def _dataset_id(symbol, start_date, end_date, candles):
    content = json.dumps(candles, sort_keys=True, separators=(",", ":"), allow_nan=False)
    content_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    key = f"{symbol}|{HISTORICAL_TIMEFRAME}|{start_date}|{end_date}|{content_hash}|auto_adjust=0"
    return hashlib.sha256(key.encode("utf-8")).hexdigest(), content_hash


def save_historical_dataset(
    symbol,
    requested_start_date,
    requested_end_date,
    candles,
    fetched_at=None,
    yfinance_version="unknown",
    db_path=None,
):
    if not candles:
        raise HistoricalDataError("Yahoo returned no daily candles for the selected range.")
    dataset_id, content_hash = _dataset_id(
        symbol, requested_start_date.isoformat(), requested_end_date.isoformat(), candles
    )
    fetched_at = format_utc(fetched_at)
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            """INSERT INTO market_historical_datasets
               (dataset_id, symbol, timeframe, source, source_timezone,
                requested_start_date, requested_end_date, data_start_date, data_end_date,
                fetched_at, yfinance_version, auto_adjust, actions_included,
                candle_count, content_sha256)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1, ?, ?)
               ON CONFLICT(dataset_id) DO UPDATE SET
                fetched_at = excluded.fetched_at,
                yfinance_version = excluded.yfinance_version""",
            (
                dataset_id, symbol, HISTORICAL_TIMEFRAME, HISTORICAL_SOURCE,
                HISTORICAL_TIMEZONE, requested_start_date.isoformat(), requested_end_date.isoformat(),
                candles[0]["candle_date"], candles[-1]["candle_date"], fetched_at,
                yfinance_version, len(candles), content_hash,
            ),
        )
        connection.executemany(
            """INSERT OR IGNORE INTO market_historical_candles
               (dataset_id, symbol, timeframe, candle_date, source_timestamp,
                open, high, low, close, adjusted_close, volume, dividends, stock_splits)
               VALUES (?, ?, '1d', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (
                    dataset_id, symbol, candle["candle_date"], candle["source_timestamp"],
                    candle["open"], candle["high"], candle["low"], candle["close"],
                    candle["adjusted_close"], candle["volume"], candle["dividends"],
                    candle["stock_splits"],
                )
                for candle in candles
            ],
        )
        connection.commit()
        return dataset_id
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _dataset_payload(connection, dataset_row, start_date=None, end_date=None):
    dataset = dict(dataset_row)
    query = "SELECT * FROM market_historical_candles WHERE dataset_id = ?"
    values = [dataset["dataset_id"]]
    if start_date:
        query += " AND candle_date >= ?"
        values.append(start_date.isoformat())
    if end_date:
        query += " AND candle_date <= ?"
        values.append(end_date.isoformat())
    query += " ORDER BY candle_date ASC"
    rows = connection.execute(query, values).fetchall()
    candles = []
    for row in rows:
        candle = dict(row)
        candle["time"] = candle["candle_date"]
        candle["complete"] = True
        candle["source"] = dataset["source"]
        candles.append(candle)
    return {"dataset": dataset, "candles": candles}


def get_historical_dataset(dataset_id, db_path=None):
    connection = get_connection(db_path)
    try:
        row = connection.execute(
            "SELECT * FROM market_historical_datasets WHERE dataset_id = ?",
            (dataset_id,),
        ).fetchone()
        return None if row is None else _dataset_payload(connection, row)
    finally:
        connection.close()


def get_latest_historical_dataset(symbol, start_date=None, end_date=None, db_path=None):
    symbol = str(symbol).upper()
    if symbol not in ALLOWED_SYMBOLS:
        raise HistoricalDataError(f"Unsupported market symbol: {symbol}.")
    connection = get_connection(db_path)
    try:
        query = "SELECT * FROM market_historical_datasets WHERE symbol = ? AND timeframe = '1d'"
        values = [symbol]
        if start_date:
            query += " AND requested_start_date <= ?"
            values.append(start_date.isoformat())
        if end_date:
            query += " AND requested_end_date >= ?"
            values.append(end_date.isoformat())
        query += " ORDER BY fetched_at DESC LIMIT 1"
        row = connection.execute(query, values).fetchone()
        return None if row is None else _dataset_payload(connection, row, start_date, end_date)
    finally:
        connection.close()


def find_cached_historical_dataset(symbol, start_date, end_date, fresh_after=None, db_path=None):
    symbol = str(symbol).upper()
    connection = get_connection(db_path)
    try:
        query = """SELECT * FROM market_historical_datasets
                   WHERE symbol = ? AND timeframe = '1d'
                     AND requested_start_date <= ? AND requested_end_date >= ?"""
        values = [symbol, start_date.isoformat(), end_date.isoformat()]
        if fresh_after is not None:
            query += " AND fetched_at >= ?"
            values.append(format_utc(fresh_after))
        query += " ORDER BY fetched_at DESC LIMIT 1"
        row = connection.execute(query, values).fetchone()
        return None if row is None else _dataset_payload(connection, row, start_date, end_date)
    finally:
        connection.close()


def get_latest_overlapping_historical_dataset(symbol, start_date, end_date, db_path=None):
    """Return the newest real snapshot with candles overlapping a requested range."""
    symbol = str(symbol).upper()
    if symbol not in ALLOWED_SYMBOLS:
        raise HistoricalDataError(f"Unsupported market symbol: {symbol}.")
    connection = get_connection(db_path)
    try:
        row = connection.execute(
            """SELECT * FROM market_historical_datasets
               WHERE symbol = ? AND timeframe = '1d'
                 AND data_start_date <= ? AND data_end_date >= ?
               ORDER BY fetched_at DESC LIMIT 1""",
            (symbol, end_date.isoformat(), start_date.isoformat()),
        ).fetchone()
        return None if row is None else _dataset_payload(connection, row, start_date, end_date)
    finally:
        connection.close()


def get_historical_candles_for_backtest(dataset_id, start_date, end_date, db_path=None):
    payload = get_historical_dataset(dataset_id, db_path)
    if payload is None:
        return None
    candles = [
        candle for candle in payload["candles"]
        if start_date <= candle["candle_date"] <= end_date
    ]
    return {"dataset": payload["dataset"], "candles": candles}

