"""Validated application operations for market-data REST endpoints."""

from models.market_data import (
    ALLOWED_SYMBOLS,
    CANDLE_INTERVAL,
    SOURCE_NAME,
    get_candles as read_candles,
    get_observations as read_observations,
    get_replay_events as read_replay_events,
    market_data_summary,
    validate_symbol,
)


def list_symbols():
    return {
        "symbols": sorted(ALLOWED_SYMBOLS),
        "source": SOURCE_NAME,
        "interval": CANDLE_INTERVAL,
    }


def candles(symbol="AAPL", limit=500):
    symbol = validate_symbol(symbol)
    rows = read_candles(symbol, limit)
    return {
        "symbol": symbol,
        "source": SOURCE_NAME,
        "interval": CANDLE_INTERVAL,
        "count": len(rows),
        "candles": rows,
    }


def observations(symbol="AAPL", limit=200):
    symbol = validate_symbol(symbol)
    rows = read_observations(symbol, limit)
    return {"symbol": symbol, "source": SOURCE_NAME, "count": len(rows), "observations": rows}


def replay(symbol="AAPL", limit=500):
    symbol = validate_symbol(symbol)
    rows = read_replay_events(symbol, limit)
    return {"symbol": symbol, "source": SOURCE_NAME, "count": len(rows), "events": rows}


def summary(symbol=None):
    if symbol is not None:
        symbol = validate_symbol(symbol)
    return {"source": SOURCE_NAME, **market_data_summary(symbol=symbol)}
