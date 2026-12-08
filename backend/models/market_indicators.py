"""Batch and rolling SMA calculations over canonical market candles."""

from __future__ import annotations

from collections import deque
from math import isfinite


SMA_SHORT_WINDOW = 20
SMA_LONG_WINDOW = 50


class RollingSMA:
    """Incremental simple moving average accumulator."""

    def __init__(self, window):
        if isinstance(window, bool) or not isinstance(window, int) or window <= 0:
            raise ValueError("SMA window must be a positive integer.")
        self.window = window
        self.values = deque()
        self.total = 0.0

    def update(self, value):
        value = float(value)
        if not isfinite(value):
            raise ValueError("SMA input values must be finite numbers.")
        self.values.append(value)
        self.total += value
        if len(self.values) > self.window:
            self.total -= self.values.popleft()
        if len(self.values) < self.window:
            return None
        return self.total / self.window


def _validate_window(short_window, long_window):
    if (
        isinstance(short_window, bool)
        or isinstance(long_window, bool)
        or not isinstance(short_window, int)
        or not isinstance(long_window, int)
        or short_window <= 0
        or long_window <= short_window
    ):
        raise ValueError("SMA windows must be positive integers and the short window must be smaller.")


def _time_key(candle):
    value = candle.get("candle_date", candle.get("date", candle.get("time")))
    if value is None:
        raise ValueError("Each candle needs a date or time key.")
    return value


def _canonical_candles(candles):
    result = []
    previous = None
    for candle in candles:
        key = _time_key(candle)
        if previous is not None:
            try:
                increasing = key > previous
            except TypeError:
                increasing = False
            if not increasing:
                raise ValueError("Candles must be unique and in chronological order.")
        close = float(candle["close"])
        if not isfinite(close) or close <= 0:
            raise ValueError("Candle closes must be finite positive values.")
        row = dict(candle)
        row["complete"] = bool(candle.get("complete", True))
        row["close"] = close
        result.append(row)
        previous = key
    return result


def _decorate_rows(candles, short_values, long_values, short_window, long_window):
    rows = []
    signals = []
    provisional_signals = []
    previous = None

    for candle, short_value, long_value in zip(candles, short_values, long_values):
        current = {
            **candle,
            "sma_short": short_value,
            "sma_long": long_value,
            "provisional": not candle["complete"],
            "signal": None,
        }
        signal_type = None
        if (
            previous is not None
            and previous["sma_short"] is not None
            and previous["sma_long"] is not None
            and short_value is not None
            and long_value is not None
        ):
            was_below_or_equal = previous["sma_short"] <= previous["sma_long"]
            was_above_or_equal = previous["sma_short"] >= previous["sma_long"]
            is_above = short_value > long_value
            is_below = short_value < long_value
            if was_below_or_equal and is_above:
                signal_type = "bullish"
            elif was_above_or_equal and is_below:
                signal_type = "bearish"

        if signal_type:
            event = {
                "time": _time_key(candle),
                "type": signal_type,
                "short_sma": short_value,
                "long_sma": long_value,
                "short_window": short_window,
                "long_window": long_window,
                "finalized": candle["complete"] and bool(previous and previous["complete"]),
            }
            if event["finalized"]:
                current["signal"] = signal_type
                signals.append(event)
            elif not candle["complete"]:
                event["finalized"] = False
                current["provisional_signal"] = signal_type
                provisional_signals.append(event)

        rows.append(current)
        previous = current

    return {
        "candles": rows,
        "signals": signals,
        "provisional_signals": provisional_signals,
        "short_window": short_window,
        "long_window": long_window,
    }


def calculate_indicators_batch(candles, short_window=SMA_SHORT_WINDOW, long_window=SMA_LONG_WINDOW):
    """Calculate each window by summing its visible slice, independently of rolling state."""
    _validate_window(short_window, long_window)
    ordered = _canonical_candles(candles)
    closes = [candle["close"] for candle in ordered]

    def values_for(window):
        values = []
        for index in range(len(closes)):
            if index + 1 < window:
                values.append(None)
            else:
                values.append(sum(closes[index + 1 - window:index + 1]) / window)
        return values

    return _decorate_rows(
        ordered, values_for(short_window), values_for(long_window), short_window, long_window
    )


def calculate_indicators_incremental(
    candles, short_window=SMA_SHORT_WINDOW, long_window=SMA_LONG_WINDOW
):
    """Calculate an ordered candle stream with rolling accumulators, rebuilding from its start.

    Callers pass the canonical current candle set. If a candle is revised, inserted late,
    or the sequence changes, supplying that new set rebuilds all later values rather than
    retaining stale rolling state.
    """
    _validate_window(short_window, long_window)
    ordered = _canonical_candles(candles)
    short_sma = RollingSMA(short_window)
    long_sma = RollingSMA(long_window)
    short_values = []
    long_values = []
    for candle in ordered:
        short_values.append(short_sma.update(candle["close"]))
        long_values.append(long_sma.update(candle["close"]))
    return _decorate_rows(ordered, short_values, long_values, short_window, long_window)
