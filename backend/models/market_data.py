"""SQLite persistence and candle construction for Yahoo Finance observations."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from models.database import get_connection


SOURCE_NAME = "Yahoo Finance via yfinance AsyncWebSocket"
CANDLE_INTERVAL = "1m"
CANDLE_SECONDS = 60
ALLOWED_SYMBOLS = frozenset({"AAPL", "MSFT"})
MAX_VOLUME_GAP_SECONDS = 60
MARKET_TZ = ZoneInfo("America/New_York")


def utc_iso(timestamp=None):
    value = datetime.now(timezone.utc) if timestamp is None else datetime.fromtimestamp(
        timestamp, timezone.utc
    )
    return value.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def observation_identity(symbol, source_timestamp):
    stable_key = f"yahoo:{symbol}:{source_timestamp}".encode("utf-8")
    return hashlib.sha256(stable_key).hexdigest()


def _market_day_bounds(source_timestamp):
    source_date = datetime.fromtimestamp(source_timestamp, MARKET_TZ).date()
    start = datetime.combine(source_date, datetime.min.time(), MARKET_TZ)
    end = datetime.combine(source_date, datetime.max.time(), MARKET_TZ)
    return int(start.timestamp()), int(end.timestamp())


def _snapshot(row):
    return {
        "symbol": row["symbol"],
        "interval": row["candle_interval"],
        "time": int(row["candle_start"]),
        "open": float(row["open"]),
        "high": float(row["high"]),
        "low": float(row["low"]),
        "close": float(row["close"]),
        "volume": None if row["volume"] is None else int(row["volume"]),
        "volume_status": row["volume_status"],
        "complete": bool(row["is_complete"]),
        "revision": int(row["revision"]),
        "source": row["source"],
        "updated_at": row["updated_at"],
    }


def _volume_for_bucket(connection, symbol, candle_start, rows):
    if not rows:
        return None, "unavailable", {}

    day_start, day_end = _market_day_bounds(int(rows[0]["source_timestamp"]))
    previous = connection.execute(
        """SELECT source_timestamp, day_volume
           FROM market_observations
           WHERE symbol = ? AND source_timestamp < ?
             AND source_timestamp >= ? AND source_timestamp <= ?
             AND day_volume IS NOT NULL
           ORDER BY source_timestamp DESC LIMIT 1""",
        (symbol, int(rows[0]["source_timestamp"]), day_start, day_end),
    ).fetchone()
    previous_time = None if previous is None else int(previous["source_timestamp"])
    previous_volume = None if previous is None else int(previous["day_volume"])
    deltas = {}
    known_values = []
    missing_value = False

    for row in rows:
        observation_id = row["observation_id"]
        timestamp = int(row["source_timestamp"])
        day_volume = None if row["day_volume"] is None else int(row["day_volume"])
        last_size = None if row["last_size"] is None else int(row["last_size"])
        delta = None
        method = "unavailable"

        # last_size is a provider-reported trade size. Prefer the cumulative
        # day_volume difference when available to avoid adding repeated sizes.
        if day_volume is not None and previous_volume is not None:
            gap = timestamp - previous_time if previous_time is not None else None
            candidate = day_volume - previous_volume
            if gap is not None and 0 <= gap <= MAX_VOLUME_GAP_SECONDS and candidate >= 0:
                delta = candidate
                method = "day_volume_delta"
            elif candidate < 0:
                method = "day_volume_reset"
        elif last_size is not None and last_size > 0:
            delta = last_size
            method = "last_size"

        deltas[observation_id] = {"delta": delta, "method": method}
        if delta is None:
            missing_value = True
        else:
            known_values.append(delta)

        if day_volume is not None:
            previous_time = timestamp
            previous_volume = day_volume

    if not known_values:
        return None, "unavailable", deltas
    status = "partial" if missing_value else "complete"
    return sum(known_values), status, deltas


def _build_candle(connection, symbol, candle_start, received_at, revision):
    rows = connection.execute(
        """SELECT observation_id, source_timestamp, first_received_at, price,
                  day_volume, last_size
           FROM market_observations
           WHERE symbol = ? AND source_timestamp >= ? AND source_timestamp < ?
             AND is_late = 0
           ORDER BY source_timestamp ASC, first_received_at ASC, observation_id ASC""",
        (symbol, candle_start, candle_start + CANDLE_SECONDS),
    ).fetchall()
    if not rows:
        return None, {}

    prices = [float(row["price"]) for row in rows]
    volume, volume_status, deltas = _volume_for_bucket(
        connection, symbol, candle_start, rows
    )
    return {
        "symbol": symbol,
        "candle_interval": CANDLE_INTERVAL,
        "candle_start": candle_start,
        "open": prices[0],
        "high": max(prices),
        "low": min(prices),
        "close": prices[-1],
        "volume": volume,
        "volume_status": volume_status,
        "is_complete": 0,
        "revision": revision,
        "source": SOURCE_NAME,
        "updated_at": received_at,
    }, deltas


def _write_candle_revision(connection, candle, received_at, reason, observation_id=None):
    snapshot = _snapshot(candle)
    event_sequence = connection.execute(
        "INSERT INTO market_event_order DEFAULT VALUES"
    ).lastrowid
    connection.execute(
        """INSERT INTO market_candle_revisions
           (event_sequence, symbol, candle_interval, candle_start, revision, received_at,
            reason, observation_id, snapshot)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            event_sequence, candle["symbol"], candle["candle_interval"], candle["candle_start"],
            candle["revision"], received_at, reason, observation_id,
            json.dumps(snapshot, separators=(",", ":")),
        ),
    )


def _candle_changed(existing, candidate):
    if existing is None:
        return True
    fields = ("open", "high", "low", "close", "volume", "volume_status", "is_complete")
    return any(existing[field] != candidate[field] for field in fields)


def finalize_due_candles(db_path=None, now_epoch=None, received_at=None):
    now_epoch = int(datetime.now(timezone.utc).timestamp()) if now_epoch is None else int(now_epoch)
    received_at = received_at or utc_iso()
    connection = get_connection(db_path)
    finalized = []
    try:
        due = connection.execute(
            """SELECT * FROM market_candles
               WHERE is_complete = 0 AND candle_start + ? <= ?
               ORDER BY candle_start ASC""",
            (CANDLE_SECONDS, now_epoch),
        ).fetchall()
        for existing in due:
            next_revision = int(existing["revision"]) + 1
            connection.execute(
                """UPDATE market_candles SET is_complete = 1, revision = ?, updated_at = ?
                   WHERE symbol = ? AND candle_interval = ? AND candle_start = ?""",
                (
                    next_revision, received_at, existing["symbol"],
                    existing["candle_interval"], existing["candle_start"],
                ),
            )
            updated = connection.execute(
                """SELECT * FROM market_candles
                   WHERE symbol = ? AND candle_interval = ? AND candle_start = ?""",
                (existing["symbol"], existing["candle_interval"], existing["candle_start"]),
            ).fetchone()
            _write_candle_revision(connection, updated, received_at, "completed")
            finalized.append(_snapshot(updated))
        connection.commit()
        return finalized
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def ingest_observation(quote, db_path=None, now_epoch=None, received_at=None):
    """Validate and persist one decoded Yahoo quote; never alters a completed bar."""
    now_epoch = int(datetime.now(timezone.utc).timestamp()) if now_epoch is None else int(now_epoch)
    received_at = received_at or utc_iso()
    symbol = quote["symbol"]
    source_timestamp = int(quote["source_timestamp"])
    candle_start = source_timestamp - (source_timestamp % CANDLE_SECONDS)
    observation_id = observation_identity(symbol, source_timestamp)
    fields = {
        "price": float(quote["price"]),
        "currency": quote.get("currency"),
        "exchange": quote.get("exchange"),
        "market_hours": quote.get("market_hours"),
        "day_volume": quote.get("day_volume"),
        "last_size": quote.get("last_size"),
    }
    finalize_due_candles(db_path, now_epoch, received_at)
    connection = get_connection(db_path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        existing_observation = connection.execute(
            "SELECT * FROM market_observations WHERE observation_id = ?",
            (observation_id,),
        ).fetchone()

        if existing_observation and all(
            existing_observation[key] == value for key, value in fields.items()
        ):
            connection.execute(
                """UPDATE market_observations
                   SET duplicate_count = duplicate_count + 1, last_received_at = ?
                   WHERE observation_id = ?""",
                (received_at, observation_id),
            )
            connection.commit()
            current = connection.execute(
                "SELECT * FROM market_observations WHERE observation_id = ?",
                (observation_id,),
            ).fetchone()
            return {
                "accepted": True,
                "duplicate": True,
                "observation": dict(current),
                "candle": None,
                "out_of_order": bool(current["out_of_order"]),
                "late": bool(current["is_late"]),
                "volume_delta": None,
                "volume_method": "duplicate",
            }

        previous_latest = connection.execute(
            "SELECT MAX(source_timestamp) AS latest FROM market_observations WHERE symbol = ?",
            (symbol,),
        ).fetchone()["latest"]
        out_of_order = previous_latest is not None and source_timestamp < int(previous_latest)
        if source_timestamp > now_epoch + 120:
            raise ValueError("Provider timestamp is too far in the future.")

        is_late = candle_start < (now_epoch - (now_epoch % CANDLE_SECONDS))
        if existing_observation is not None:
            revision = int(existing_observation["revision"]) + 1
            connection.execute(
                """UPDATE market_observations SET
                   last_received_at = ?, price = ?, currency = ?, exchange = ?,
                   market_hours = ?, day_volume = ?, last_size = ?, revision = ?,
                   out_of_order = ?, is_late = ?
                   WHERE observation_id = ?""",
                (
                    received_at, fields["price"], fields["currency"], fields["exchange"],
                    fields["market_hours"], fields["day_volume"], fields["last_size"],
                    revision, int(out_of_order), int(is_late), observation_id,
                ),
            )
        else:
            revision = 1
            connection.execute(
                """INSERT INTO market_observations
                   (observation_id, symbol, source, source_timestamp, first_received_at,
                    last_received_at, price, currency, exchange, market_hours, day_volume,
                    last_size, revision, out_of_order, is_late)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    observation_id, symbol, SOURCE_NAME, source_timestamp, received_at,
                    received_at, fields["price"], fields["currency"], fields["exchange"],
                    fields["market_hours"], fields["day_volume"], fields["last_size"],
                    revision, int(out_of_order), int(is_late),
                ),
            )

        candle = None
        volume_delta = None
        volume_method = "late_observation" if is_late else "unavailable"
        applied = False
        candle_revision = None
        if not is_late:
            old_candle = connection.execute(
                """SELECT * FROM market_candles
                   WHERE symbol = ? AND candle_interval = ? AND candle_start = ?""",
                (symbol, CANDLE_INTERVAL, candle_start),
            ).fetchone()
            if old_candle and old_candle["is_complete"]:
                is_late = True
                connection.execute(
                    "UPDATE market_observations SET is_late = 1 WHERE observation_id = ?",
                    (observation_id,),
                )
                volume_method = "completed_candle_unchanged"
            else:
                next_revision = 1 if old_candle is None else int(old_candle["revision"]) + 1
                candidate, volume_deltas = _build_candle(
                    connection, symbol, candle_start, received_at, next_revision
                )
                if candidate is not None:
                    volume_info = volume_deltas.get(observation_id, {})
                    volume_delta = volume_info.get("delta")
                    volume_method = volume_info.get("method", "unavailable")
                    if _candle_changed(old_candle, candidate):
                        connection.execute(
                            """INSERT INTO market_candles
                               (symbol, candle_interval, candle_start, open, high, low, close,
                                volume, volume_status, is_complete, revision, source, updated_at)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                               ON CONFLICT(symbol, candle_interval, candle_start) DO UPDATE SET
                                 open = excluded.open, high = excluded.high, low = excluded.low,
                                 close = excluded.close, volume = excluded.volume,
                                 volume_status = excluded.volume_status,
                                 is_complete = 0, revision = excluded.revision,
                                 source = excluded.source, updated_at = excluded.updated_at""",
                            (
                                candidate["symbol"], candidate["candle_interval"],
                                candidate["candle_start"], candidate["open"], candidate["high"],
                                candidate["low"], candidate["close"], candidate["volume"],
                                candidate["volume_status"], candidate["revision"],
                                candidate["source"], candidate["updated_at"],
                            ),
                        )
                        candle = connection.execute(
                            """SELECT * FROM market_candles
                               WHERE symbol = ? AND candle_interval = ? AND candle_start = ?""",
                            (symbol, CANDLE_INTERVAL, candle_start),
                        ).fetchone()
                        _write_candle_revision(
                            connection, candle, received_at,
                            "observation_revision" if revision > 1 else "observation",
                            observation_id,
                        )
                        candle_revision = int(candle["revision"])
                        applied = True
                    else:
                        candle = old_candle

        observation_row = connection.execute(
            "SELECT * FROM market_observations WHERE observation_id = ?",
            (observation_id,),
        ).fetchone()
        snapshot = None if candle is None else _snapshot(candle)
        event_sequence = connection.execute(
            "INSERT INTO market_event_order DEFAULT VALUES"
        ).lastrowid
        connection.execute(
            """INSERT INTO market_observation_revisions
               (event_sequence, observation_id, revision, symbol, source_timestamp, received_at, price,
                day_volume, last_size, volume_delta, volume_method, candle_start,
                candle_applied, candle_revision, candle_snapshot)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                event_sequence, observation_id, revision, symbol, source_timestamp, received_at,
                fields["price"], fields["day_volume"], fields["last_size"], volume_delta,
                volume_method, candle_start, int(applied), candle_revision,
                None if snapshot is None else json.dumps(snapshot, separators=(",", ":")),
            ),
        )
        connection.commit()
        return {
            "accepted": True,
            "duplicate": False,
            "observation": dict(observation_row),
            "candle": None if candle is None else _snapshot(candle),
            "out_of_order": out_of_order,
            "late": is_late,
            "volume_delta": volume_delta,
            "volume_method": volume_method,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def _validate_symbol(symbol):
    normalized = str(symbol or "").strip().upper()
    if normalized not in ALLOWED_SYMBOLS:
        raise ValueError("Supported symbols: AAPL, MSFT.")
    return normalized


def _validate_provider_number(value, field, *, integer=False, positive=False):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError(f"Yahoo quote contains an invalid {field}.")
    try:
        if integer:
            numeric = float(value)
            if not math.isfinite(numeric) or not numeric.is_integer():
                raise ValueError
            parsed = int(numeric)
        else:
            parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f"Yahoo quote contains an invalid {field}.") from None
    if isinstance(parsed, float) and not math.isfinite(parsed):
        raise ValueError(f"Yahoo quote contains an invalid {field}.")
    if parsed < 0 or (positive and parsed <= 0):
        raise ValueError(f"Yahoo quote contains an invalid {field}.")
    return parsed


def normalize_yahoo_quote(message, received_epoch=None):
    if not isinstance(message, dict) or message.get("error"):
        raise ValueError("Yahoo sent an unrecognized quote message.")
    symbol = _validate_symbol(message.get("id"))
    source_timestamp = _validate_provider_number(message.get("time"), "timestamp", integer=True)
    price = _validate_provider_number(message.get("price"), "price", positive=True)
    if source_timestamp is None or price is None:
        raise ValueError("Yahoo quote is missing its price or source timestamp.")
    if source_timestamp < 946684800:
        raise ValueError("Yahoo quote timestamp is outside the supported date range.")
    if received_epoch is not None and source_timestamp > int(received_epoch) + 120:
        raise ValueError("Yahoo quote timestamp is too far in the future.")
    return {
        "symbol": symbol,
        "source_timestamp": source_timestamp,
        "price": price,
        "currency": str(message.get("currency") or "")[:12] or None,
        "exchange": str(message.get("exchange") or "")[:40] or None,
        "market_hours": _validate_provider_number(message.get("market_hours"), "market hours", integer=True),
        "day_volume": _validate_provider_number(message.get("day_volume"), "day volume", integer=True),
        "last_size": _validate_provider_number(message.get("last_size"), "last size", integer=True),
    }


def get_candles(symbol, limit=500, db_path=None, now_epoch=None):
    symbol = _validate_symbol(symbol)
    if isinstance(limit, bool) or not 1 <= int(limit) <= 1000:
        raise ValueError("limit must be between 1 and 1000.")
    finalize_due_candles(db_path, now_epoch)
    connection = get_connection(db_path)
    try:
        rows = connection.execute(
            """SELECT * FROM (
                   SELECT * FROM market_candles
                   WHERE symbol = ? AND candle_interval = ?
                   ORDER BY candle_start DESC LIMIT ?
               ) ORDER BY candle_start ASC""",
            (symbol, CANDLE_INTERVAL, int(limit)),
        ).fetchall()
        return [_snapshot(row) for row in rows]
    finally:
        connection.close()


def get_observations(symbol, limit=200, db_path=None):
    symbol = _validate_symbol(symbol)
    if isinstance(limit, bool) or not 1 <= int(limit) <= 1000:
        raise ValueError("limit must be between 1 and 1000.")
    connection = get_connection(db_path)
    try:
        rows = connection.execute(
            """SELECT observation_id, symbol, source, source_timestamp,
                      first_received_at, last_received_at, price, currency,
                      exchange, market_hours, day_volume, last_size, revision,
                      duplicate_count, out_of_order, is_late
               FROM market_observations WHERE symbol = ?
               ORDER BY source_timestamp DESC, last_received_at DESC LIMIT ?""",
            (symbol, int(limit)),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        connection.close()


def get_replay_events(symbol, limit=500, db_path=None):
    symbol = _validate_symbol(symbol)
    if isinstance(limit, bool) or not 1 <= int(limit) <= 2000:
        raise ValueError("limit must be between 1 and 2000.")
    connection = get_connection(db_path)
    try:
        observation_rows = connection.execute(
            """SELECT event_sequence, revision_id, observation_id, revision, source_timestamp,
                      received_at, price, day_volume, last_size, volume_delta,
                      volume_method, candle_start, candle_applied, candle_revision,
                      candle_snapshot
               FROM market_observation_revisions WHERE symbol = ?
               ORDER BY event_sequence DESC LIMIT ?""",
            (symbol, int(limit)),
        ).fetchall()
        candle_rows = connection.execute(
            """SELECT event_sequence, candle_start, revision, received_at, snapshot
               FROM market_candle_revisions
               WHERE symbol = ? AND reason = 'completed'
               ORDER BY event_sequence DESC LIMIT ?""",
            (symbol, int(limit)),
        ).fetchall()

        events = []
        for row in observation_rows:
            events.append({
                "kind": "observation",
                "event_sequence": int(row["event_sequence"]),
                "event_id": f"observation:{row['revision_id']}",
                "observation_id": row["observation_id"],
                "revision": int(row["revision"]),
                "source_timestamp": int(row["source_timestamp"]),
                "received_at": row["received_at"],
                "price": float(row["price"]),
                "day_volume": row["day_volume"],
                "last_size": row["last_size"],
                "volume_delta": row["volume_delta"],
                "volume_method": row["volume_method"],
                "candle_start": row["candle_start"],
                "candle_applied": bool(row["candle_applied"]),
                "candle_revision": row["candle_revision"],
                "candle": None if row["candle_snapshot"] is None else json.loads(row["candle_snapshot"]),
            })
        for row in candle_rows:
            events.append({
                "kind": "candle_completed",
                "event_sequence": int(row["event_sequence"]),
                "event_id": f"candle:{row['candle_start']}:{row['revision']}",
                "source_timestamp": int(row["candle_start"]),
                "received_at": row["received_at"],
                "candle_start": int(row["candle_start"]),
                "candle_applied": True,
                "candle": json.loads(row["snapshot"]),
            })
        events.sort(key=lambda event: event["event_sequence"])
        return events[-int(limit):]
    finally:
        connection.close()


def get_latest_observation(symbol, db_path=None):
    symbol = _validate_symbol(symbol)
    connection = get_connection(db_path)
    try:
        row = connection.execute(
            """SELECT observation_id, symbol, source, source_timestamp,
                      last_received_at AS received_at, price, currency, exchange,
                      market_hours, day_volume, last_size, revision, duplicate_count
               FROM market_observations WHERE symbol = ? AND is_late = 0
               ORDER BY source_timestamp DESC, last_received_at DESC LIMIT 1""",
            (symbol,),
        ).fetchone()
        return None if row is None else dict(row)
    finally:
        connection.close()


def validate_symbol(symbol):
    return _validate_symbol(symbol)


def market_data_summary(db_path=None, symbol=None):
    connection = get_connection(db_path)
    try:
        if symbol is None:
            query = """SELECT COUNT(*) AS observation_count,
                             SUM(duplicate_count) AS duplicate_receipts,
                             SUM(CASE WHEN out_of_order = 1 THEN 1 ELSE 0 END) AS out_of_order_count,
                             SUM(CASE WHEN is_late = 1 THEN 1 ELSE 0 END) AS late_count
                      FROM market_observations"""
            values = ()
            candle_query = "SELECT COUNT(*) FROM market_candles"
            candle_values = ()
        else:
            symbol = _validate_symbol(symbol)
            query = """SELECT COUNT(*) AS observation_count,
                             SUM(duplicate_count) AS duplicate_receipts,
                             SUM(CASE WHEN out_of_order = 1 THEN 1 ELSE 0 END) AS out_of_order_count,
                             SUM(CASE WHEN is_late = 1 THEN 1 ELSE 0 END) AS late_count
                      FROM market_observations WHERE symbol = ?"""
            values = (symbol,)
            candle_query = "SELECT COUNT(*) FROM market_candles WHERE symbol = ?"
            candle_values = (symbol,)
        row = connection.execute(
            query, values
        ).fetchone()
        candles = connection.execute(candle_query, candle_values).fetchone()[0]
        return {
            "observation_count": int(row["observation_count"] or 0),
            "duplicate_receipts": int(row["duplicate_receipts"] or 0),
            "out_of_order_count": int(row["out_of_order_count"] or 0),
            "late_count": int(row["late_count"] or 0),
            "candle_count": int(candles),
        }
    finally:
        connection.close()
