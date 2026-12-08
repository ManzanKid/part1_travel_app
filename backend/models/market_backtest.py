"""Deterministic long-only paper simulation for completed daily candles."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import math

from models.database import get_connection
from models.market_history import format_utc
from models.market_indicators import calculate_indicators_incremental


DEFAULT_INITIAL_CASH_CENTS = 1_000_000
DEFAULT_COMMISSION_BPS = 0
DEFAULT_SLIPPAGE_BPS = 0
BPS_DIVISOR = Decimal(10_000)


def _validate_integer(value, name, minimum=0, maximum=10_000):
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer between {minimum} and {maximum}.")


def _price_cents(value, name):
    try:
        amount = Decimal(str(value))
    except Exception:
        raise ValueError(f"{name} must be a positive price.") from None
    if not amount.is_finite() or amount <= 0:
        raise ValueError(f"{name} must be a positive price.")
    return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _fill_price_cents(open_price, side, slippage_bps):
    base = Decimal(_price_cents(open_price, "open"))
    fraction = Decimal(slippage_bps) / BPS_DIVISOR
    multiplier = Decimal(1) + fraction if side == "buy" else Decimal(1) - fraction
    price = int((base * multiplier).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if price <= 0:
        raise ValueError("Slippage assumptions produce an invalid fill price.")
    return price


def _fee_cents(notional_cents, commission_bps):
    return int(
        (Decimal(notional_cents) * Decimal(commission_bps) / BPS_DIVISOR).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def _validate_candles(candles):
    if not candles:
        raise ValueError("The selected dataset has no daily candles.")
    previous_date = None
    normalized = []
    for original in candles:
        row = dict(original)
        candle_date = str(row.get("candle_date", row.get("date", "")))
        try:
            datetime.strptime(candle_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Daily candles must have YYYY-MM-DD dates.") from None
        if previous_date is not None and candle_date <= previous_date:
            raise ValueError("Daily candles must be unique and in chronological order.")
        if not bool(row.get("complete", True)):
            raise ValueError("Backtests can use completed daily candles only.")
        for field in ("open", "high", "low", "close"):
            try:
                price = float(row[field])
            except (TypeError, ValueError, KeyError, OverflowError):
                raise ValueError(f"Daily candle {candle_date} has invalid {field} data.") from None
            if not math.isfinite(price) or price <= 0:
                raise ValueError(f"Daily candle {candle_date} has invalid {field} data.")
            row[field] = price
        if row["low"] > min(row["open"], row["close"]) or row["high"] < max(row["open"], row["close"]) or row["low"] > row["high"]:
            raise ValueError(f"Daily candle {candle_date} has inconsistent OHLC values.")
        row["candle_date"] = candle_date
        row["complete"] = True
        normalized.append(row)
        previous_date = candle_date
    return normalized


def _order_id(signal_index, side, signal_date):
    return f"{signal_index:04d}-{side}-{signal_date}"


def simulate_sma_backtest(
    candles,
    start_date=None,
    end_date=None,
    initial_cash_cents=DEFAULT_INITIAL_CASH_CENTS,
    commission_bps=DEFAULT_COMMISSION_BPS,
    slippage_bps=DEFAULT_SLIPPAGE_BPS,
    short_window=20,
    long_window=50,
):
    """Run signals at daily closes and fill at the next in-range daily open."""
    _validate_integer(initial_cash_cents, "Initial cash cents", minimum=1, maximum=10**12)
    _validate_integer(commission_bps, "Commission basis points")
    _validate_integer(slippage_bps, "Slippage basis points", maximum=9_999)
    normalized = _validate_candles(candles)
    start_date = start_date or normalized[0]["candle_date"]
    end_date = end_date or normalized[-1]["candle_date"]
    if start_date > end_date:
        raise ValueError("Backtest start date must be on or before end date.")

    # Calculate on all available earlier bars to warm up the moving averages,
    # then make decisions only inside the selected backtest range.
    indicators = calculate_indicators_incremental(
        normalized, short_window=short_window, long_window=long_window
    )
    selected = [
        row for row in indicators["candles"]
        if start_date <= row["candle_date"] <= end_date
    ]
    if not selected:
        raise ValueError("No completed candles fall inside the selected backtest dates.")

    cash = initial_cash_cents
    shares = 0
    cost_basis = 0
    entry_date = None
    entry_price_cents = None
    realized_pnl = 0
    pending = None
    orders = []
    trades = []
    equity_curve = []
    peak_equity = initial_cash_cents
    max_drawdown_bps = 0

    for index, candle in enumerate(selected):
        daily_date = candle["candle_date"]

        if pending is not None:
            order = {
                "order_id": pending["order_id"],
                "side": pending["side"],
                "signal": pending["signal"],
                "signal_date": pending["signal_date"],
                "status": "pending",
                "quantity": 0,
                "fill_date": None,
                "market_open_cents": None,
                "fill_price_cents": None,
                "commission_cents": 0,
                "slippage_bps": slippage_bps,
                "cash_after_cents": cash,
                "shares_after": shares,
                "message": None,
            }
            open_cents = _price_cents(candle["open"], "open")
            fill_cents = _fill_price_cents(candle["open"], pending["side"], slippage_bps)
            if pending["side"] == "buy":
                commission_rate = Decimal(commission_bps) / BPS_DIVISOR
                max_shares = int(
                    Decimal(cash) // (Decimal(fill_cents) * (Decimal(1) + commission_rate))
                )
                quantity = max_shares
                while quantity > 0:
                    notional = fill_cents * quantity
                    fee = _fee_cents(notional, commission_bps)
                    total = notional + fee
                    if total <= cash:
                        break
                    quantity -= 1
                if quantity <= 0:
                    order.update({
                        "status": "rejected",
                        "fill_date": daily_date,
                        "market_open_cents": open_cents,
                        "fill_price_cents": fill_cents,
                        "message": "Insufficient cash for one whole share under the selected assumptions.",
                    })
                else:
                    notional = fill_cents * quantity
                    fee = _fee_cents(notional, commission_bps)
                    cash -= notional + fee
                    shares = quantity
                    cost_basis = notional + fee
                    entry_date = daily_date
                    entry_price_cents = fill_cents
                    order.update({
                        "status": "filled",
                        "quantity": quantity,
                        "fill_date": daily_date,
                        "market_open_cents": open_cents,
                        "fill_price_cents": fill_cents,
                        "commission_cents": fee,
                        "cash_after_cents": cash,
                        "shares_after": shares,
                    })
            else:
                quantity = shares
                notional = fill_cents * quantity
                fee = _fee_cents(notional, commission_bps)
                proceeds = notional - fee
                trade_realized = proceeds - cost_basis
                cash += proceeds
                realized_pnl += trade_realized
                trades.append({
                    "trade_id": f"T{len(trades) + 1:04d}",
                    "side": "long",
                    "quantity": quantity,
                    "entry_date": entry_date,
                    "exit_date": daily_date,
                    "entry_price_cents": entry_price_cents,
                    "exit_price_cents": fill_cents,
                    "cost_basis_cents": cost_basis,
                    "exit_commission_cents": fee,
                    "proceeds_cents": proceeds,
                    "realized_pnl_cents": trade_realized,
                })
                shares = 0
                cost_basis = 0
                entry_date = None
                entry_price_cents = None
                order.update({
                    "status": "filled",
                    "quantity": quantity,
                    "fill_date": daily_date,
                    "market_open_cents": open_cents,
                    "fill_price_cents": fill_cents,
                    "commission_cents": fee,
                    "cash_after_cents": cash,
                    "shares_after": shares,
                })
            orders.append(order)
            pending = None

        close_cents = _price_cents(candle["close"], "close")
        position_value = shares * close_cents
        unrealized = position_value - cost_basis if shares else 0
        equity = cash + position_value
        peak_equity = max(peak_equity, equity)
        drawdown = 0 if peak_equity <= 0 else int(
            ((peak_equity - equity) * 10_000) // peak_equity
        )
        max_drawdown_bps = max(max_drawdown_bps, drawdown)
        equity_curve.append({
            "date": daily_date,
            "cash_cents": cash,
            "shares": shares,
            "close_cents": close_cents,
            "position_value_cents": position_value,
            "cost_basis_cents": cost_basis,
            "realized_pnl_cents": realized_pnl,
            "unrealized_pnl_cents": unrealized,
            "equity_cents": equity,
            "drawdown_bps": drawdown,
        })

        signal = candle.get("signal")
        side = None
        if signal == "bullish" and shares == 0:
            side = "buy"
        elif signal == "bearish" and shares > 0:
            side = "sell"
        if side:
            pending = {
                "order_id": _order_id(len(orders) + 1, side, daily_date),
                "side": side,
                "signal": signal,
                "signal_date": daily_date,
            }

    if pending is not None:
        orders.append({
            "order_id": pending["order_id"],
            "side": pending["side"],
            "signal": pending["signal"],
            "signal_date": pending["signal_date"],
            "status": "pending",
            "quantity": 0,
            "fill_date": None,
            "market_open_cents": None,
            "fill_price_cents": None,
            "commission_cents": 0,
            "slippage_bps": slippage_bps,
            "cash_after_cents": cash,
            "shares_after": shares,
            "message": "No later candle is available inside this backtest range; this order was not filled.",
        })

    ending_equity = equity_curve[-1]["equity_cents"]
    total_return_bps = int(
        ((ending_equity - initial_cash_cents) * 10_000) // initial_cash_cents
    )
    summary = {
        "initial_cash_cents": initial_cash_cents,
        "cash_balance_cents": cash,
        "shares_held": shares,
        "position_cost_basis_cents": cost_basis,
        "position_average_entry_cents": (cost_basis // shares) if shares else None,
        "position_market_value_cents": equity_curve[-1]["position_value_cents"],
        "realized_pnl_cents": realized_pnl,
        "unrealized_pnl_cents": equity_curve[-1]["unrealized_pnl_cents"],
        "total_equity_cents": ending_equity,
        "strategy_return_bps": total_return_bps,
        "max_drawdown_bps": max_drawdown_bps,
        "trade_count": len(trades),
        "order_count": len(orders),
        "winning_trades": sum(1 for trade in trades if trade["realized_pnl_cents"] > 0),
        "losing_trades": sum(1 for trade in trades if trade["realized_pnl_cents"] < 0),
        "pending_order_count": sum(1 for order in orders if order["status"] == "pending"),
    }
    return {
        "timeframe": "1d",
        "start_date": selected[0]["candle_date"],
        "end_date": selected[-1]["candle_date"],
        "strategy": {
            "name": "SMA 20/50 crossover",
            "short_window": short_window,
            "long_window": long_window,
            "buy_rule": "Buy at the next completed daily candle open after a bullish crossover when flat.",
            "sell_rule": "Sell at the next completed daily candle open after a bearish crossover when holding long.",
            "commission_bps": commission_bps,
            "slippage_bps": slippage_bps,
            "long_only": True,
        },
        "summary": summary,
        "signals": [
            signal for signal in indicators["signals"]
            if start_date <= signal["time"] <= end_date
        ],
        "orders": orders,
        "trades": trades,
        "equity_curve": equity_curve,
        "hypothetical": True,
    }


def deterministic_backtest_id(dataset_id, symbol, start_date, end_date, initial_cash_cents, commission_bps, slippage_bps):
    key = {
        "dataset_id": dataset_id,
        "symbol": symbol,
        "timeframe": "1d",
        "start_date": start_date,
        "end_date": end_date,
        "initial_cash_cents": initial_cash_cents,
        "commission_bps": commission_bps,
        "slippage_bps": slippage_bps,
        "short_window": 20,
        "long_window": 50,
    }
    return hashlib.sha256(
        json.dumps(key, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def save_backtest_result(
    backtest_id,
    dataset_id,
    symbol,
    start_date,
    end_date,
    initial_cash_cents,
    commission_bps,
    slippage_bps,
    result,
    created_at=None,
    db_path=None,
):
    connection = get_connection(db_path)
    try:
        connection.execute(
            """INSERT OR IGNORE INTO market_backtest_runs
               (backtest_id, dataset_id, symbol, timeframe, start_date, end_date,
                initial_cash_cents, commission_bps, slippage_bps, created_at, result_json)
               VALUES (?, ?, ?, '1d', ?, ?, ?, ?, ?, ?, ?)""",
            (
                backtest_id, dataset_id, symbol, start_date, end_date,
                initial_cash_cents, commission_bps, slippage_bps,
                created_at or format_utc(),
                json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False),
            ),
        )
        connection.commit()
        row = connection.execute(
            "SELECT result_json FROM market_backtest_runs WHERE backtest_id = ?",
            (backtest_id,),
        ).fetchone()
        return json.loads(row["result_json"])
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def get_backtest_result(backtest_id, db_path=None):
    connection = get_connection(db_path)
    try:
        row = connection.execute(
            "SELECT result_json FROM market_backtest_runs WHERE backtest_id = ?",
            (backtest_id,),
        ).fetchone()
        return None if row is None else json.loads(row["result_json"])
    finally:
        connection.close()

