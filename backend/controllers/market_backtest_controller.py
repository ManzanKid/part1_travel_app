"""Deterministic paper-backtest persistence and retrieval."""

from datetime import date

from models.market_backtest import (
    DEFAULT_COMMISSION_BPS,
    DEFAULT_INITIAL_CASH_CENTS,
    DEFAULT_SLIPPAGE_BPS,
    deterministic_backtest_id,
    get_backtest_result,
    save_backtest_result,
    simulate_sma_backtest,
)
from models.market_data import validate_symbol
from models.market_history import get_historical_dataset


def run_backtest(
    symbol,
    dataset_id,
    start_date,
    end_date,
    initial_cash_cents=DEFAULT_INITIAL_CASH_CENTS,
    commission_bps=DEFAULT_COMMISSION_BPS,
    slippage_bps=DEFAULT_SLIPPAGE_BPS,
    db_path=None,
):
    symbol = validate_symbol(symbol)
    start = date.fromisoformat(str(start_date))
    end = date.fromisoformat(str(end_date))
    if start > end:
        raise ValueError("Backtest start date must be on or before end date.")
    payload = get_historical_dataset(dataset_id, db_path)
    if payload is None:
        raise ValueError("Load historical Yahoo data before running a backtest.")
    dataset = payload["dataset"]
    if dataset["symbol"] != symbol:
        raise ValueError("The selected dataset belongs to a different symbol.")
    if start.isoformat() < dataset["requested_start_date"] or end.isoformat() > dataset["requested_end_date"]:
        raise ValueError("Backtest dates must stay inside the selected historical dataset range.")

    candles = payload["candles"]
    warmup_count = sum(candle["candle_date"] <= end.isoformat() for candle in candles)
    if warmup_count < 50:
        raise ValueError("At least 50 completed daily candles are needed to calculate SMA 50.")
    if not any(start.isoformat() <= candle["candle_date"] <= end.isoformat() for candle in candles):
        raise ValueError("No completed daily candles fall inside the selected backtest dates.")

    backtest_id = deterministic_backtest_id(
        dataset_id, symbol, start.isoformat(), end.isoformat(),
        initial_cash_cents, commission_bps, slippage_bps,
    )
    existing = get_backtest_result(backtest_id, db_path)
    if existing is not None:
        return existing

    result = simulate_sma_backtest(
        candles,
        start.isoformat(),
        end.isoformat(),
        initial_cash_cents=initial_cash_cents,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
    )
    result.update({
        "backtest_id": backtest_id,
        "symbol": symbol,
        "dataset_id": dataset_id,
        "dataset_content_sha256": dataset["content_sha256"],
        "source": dataset["source"],
        "dataset_fetched_at": dataset["fetched_at"],
    })
    return save_backtest_result(
        backtest_id,
        dataset_id,
        symbol,
        start.isoformat(),
        end.isoformat(),
        initial_cash_cents,
        commission_bps,
        slippage_bps,
        result,
        db_path=db_path,
    )


def get_backtest(backtest_id, db_path=None):
    return get_backtest_result(backtest_id, db_path)
