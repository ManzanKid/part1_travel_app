"""Indicator reads over the canonical stored candle sets."""

from models.market_data import CANDLE_INTERVAL, SOURCE_NAME, get_candles, validate_symbol
from models.market_history import get_historical_dataset, get_latest_historical_dataset
from models.market_indicators import calculate_indicators_batch


def indicators(symbol="AAPL", timeframe="1m", dataset_id=None, limit=1000, db_path=None):
    symbol = validate_symbol(symbol)
    if timeframe == CANDLE_INTERVAL:
        candles = get_candles(symbol, limit=limit, db_path=db_path)
        result = calculate_indicators_batch(candles)
        return {"symbol": symbol, "timeframe": timeframe, "source": SOURCE_NAME, **result}
    if timeframe == "1d":
        payload = (
            get_historical_dataset(dataset_id, db_path)
            if dataset_id
            else get_latest_historical_dataset(symbol, db_path=db_path)
        )
        if payload is None:
            return {
                "symbol": symbol,
                "timeframe": "1d",
                "source": "Yahoo Finance historical daily data",
                "dataset": None,
                **calculate_indicators_batch([]),
            }
        if payload["dataset"]["symbol"] != symbol:
            raise ValueError("The selected historical dataset belongs to a different symbol.")
        return {
            "symbol": symbol,
            "timeframe": "1d",
            "source": payload["dataset"]["source"],
            "dataset": payload["dataset"],
            **calculate_indicators_batch(payload["candles"]),
        }
    raise ValueError("timeframe must be '1m' or '1d'.")
