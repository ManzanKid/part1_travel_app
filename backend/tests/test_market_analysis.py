"""Indicator, Yahoo-history cache, and deterministic paper-backtest tests."""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

from models.database import create_tables
from models.market_backtest import simulate_sma_backtest
from models.market_history import (
    HistoricalDataError,
    HistoricalProviderUnavailable,
    normalize_daily_candles,
    save_historical_dataset,
    get_historical_dataset,
    validate_history_range,
)
from models.market_indicators import (
    calculate_indicators_batch,
    calculate_indicators_incremental,
)
from services.market_history_service import download_yahoo_daily_history, load_historical_data


class MarketAnalysisTestCase(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        self.db_path = Path(handle.name)
        handle.close()
        connection = sqlite3.connect(self.db_path)
        connection.execute("PRAGMA foreign_keys = ON")
        create_tables(connection)
        connection.close()

    def tearDown(self):
        self.db_path.unlink(missing_ok=True)

    @staticmethod
    def indicators_candles(closes, incomplete_last=False):
        base = date(2025, 1, 1)
        rows = []
        for index, close in enumerate(closes):
            rows.append({
                "candle_date": (base + timedelta(days=index)).isoformat(),
                "open": float(close),
                "high": float(close) + 1,
                "low": max(0.01, float(close) - 1),
                "close": float(close),
                "complete": not (incomplete_last and index == len(closes) - 1),
            })
        return rows

    def historical_rows(self, start=date(2026, 1, 2), count=60):
        rows = []
        for offset in range(count):
            day = start + timedelta(days=offset)
            price = 100.0 + offset
            rows.append({
                "candle_date": day.isoformat(),
                "source_timestamp": int(datetime(day.year, day.month, day.day, tzinfo=ZoneInfo("America/New_York")).timestamp()),
                "open": price,
                "high": price + 2,
                "low": price - 2,
                "close": price + 1,
                "adjusted_close": price + 0.5,
                "volume": 10_000 + offset,
                "dividends": 0.0,
                "stock_splits": 0.0,
            })
        return rows

    def test_sma20_sma50_match_independent_hand_calculation_and_warmup(self):
        candles = self.indicators_candles([float(value) for value in range(1, 61)])
        result = calculate_indicators_batch(candles)
        rows = result["candles"]

        self.assertIsNone(rows[18]["sma_short"])
        self.assertAlmostEqual(rows[19]["sma_short"], sum(range(1, 21)) / 20)
        self.assertIsNone(rows[48]["sma_long"])
        self.assertAlmostEqual(rows[49]["sma_long"], sum(range(1, 51)) / 50)
        self.assertAlmostEqual(rows[59]["sma_short"], sum(range(41, 61)) / 20)
        self.assertAlmostEqual(rows[59]["sma_long"], sum(range(11, 61)) / 50)

    def test_batch_and_incremental_smas_and_signals_match(self):
        candles = self.indicators_candles([3, 2, 1, 2, 3, 4, 3, 2, 1, 4, 6, 8])
        batch = calculate_indicators_batch(candles, short_window=2, long_window=3)
        incremental = calculate_indicators_incremental(candles, short_window=2, long_window=3)
        self.assertEqual(batch["signals"], incremental["signals"])
        self.assertEqual(batch["provisional_signals"], incremental["provisional_signals"])
        for batch_row, rolling_row in zip(batch["candles"], incremental["candles"]):
            self.assertEqual(batch_row["sma_short"], rolling_row["sma_short"])
            self.assertEqual(batch_row["sma_long"], rolling_row["sma_long"])
        self.assertEqual([event["type"] for event in batch["signals"][:2]], ["bullish", "bearish"])
        self.assertEqual([event["time"] for event in batch["signals"][:2]], [
            candles[4]["candle_date"], candles[7]["candle_date"],
        ])

    def test_incomplete_live_candle_can_be_provisional_but_not_final_signal(self):
        candles = self.indicators_candles([3, 2, 1, 2, 3], incomplete_last=True)
        result = calculate_indicators_batch(candles, short_window=2, long_window=3)
        self.assertEqual(result["signals"], [])
        self.assertEqual([event["type"] for event in result["provisional_signals"]], ["bullish"])
        self.assertFalse(result["provisional_signals"][0]["finalized"])
        self.assertTrue(result["candles"][-1]["provisional"])

    def test_revised_candle_rebuild_and_duplicate_or_out_of_order_inputs_are_safe(self):
        original = self.indicators_candles([4, 3, 2, 3, 4, 2, 1, 5])
        changed = [dict(row) for row in original]
        changed[3]["close"] = 20.0
        recalculated = calculate_indicators_batch(changed, short_window=2, long_window=3)
        incremental_rebuild = calculate_indicators_incremental(changed, short_window=2, long_window=3)
        self.assertEqual(recalculated["signals"], incremental_rebuild["signals"])
        self.assertEqual(recalculated["candles"][-1]["sma_long"], incremental_rebuild["candles"][-1]["sma_long"])
        with self.assertRaisesRegex(ValueError, "unique and in chronological order"):
            calculate_indicators_batch([original[0], original[0]])
        with self.assertRaisesRegex(ValueError, "unique and in chronological order"):
            calculate_indicators_batch([original[1], original[0]])

    def test_yahoo_daily_validation_rejects_bad_ohlcv_duplicate_and_order(self):
        valid = self.historical_rows(count=2)
        self.assertEqual(len(normalize_daily_candles("AAPL", valid)), 2)
        invalid_ohlc = [dict(valid[0], low=500.0)]
        invalid_volume = [dict(valid[0], volume=-1)]
        invalid_timestamp = [dict(valid[0], source_timestamp=valid[0]["source_timestamp"] + 86_400)]
        fractional_timestamp = [dict(valid[0], source_timestamp=valid[0]["source_timestamp"] + 0.5)]
        with self.assertRaises(HistoricalDataError):
            normalize_daily_candles("AAPL", invalid_ohlc)
        with self.assertRaises(HistoricalDataError):
            normalize_daily_candles("AAPL", invalid_volume)
        with self.assertRaises(HistoricalDataError):
            normalize_daily_candles("AAPL", invalid_timestamp)
        with self.assertRaises(HistoricalDataError):
            normalize_daily_candles("AAPL", fractional_timestamp)
        with self.assertRaisesRegex(HistoricalDataError, "unique dates"):
            normalize_daily_candles("AAPL", [valid[0], valid[0]])
        with self.assertRaisesRegex(HistoricalDataError, "unique dates"):
            normalize_daily_candles("AAPL", [valid[1], valid[0]])

    def test_history_date_range_defaults_to_completed_daily_data(self):
        today = date(2026, 12, 8)
        symbol, start, end = validate_history_range("aapl", today=today)
        self.assertEqual(symbol, "AAPL")
        self.assertEqual(end, today - timedelta(days=1))
        self.assertEqual((end - start).days + 1, 365)
        with self.assertRaisesRegex(HistoricalDataError, "before today"):
            validate_history_range("MSFT", end_date=today, today=today)
        with self.assertRaises(HistoricalDataError):
            validate_history_range("UNKNOWN", today=today)

    def test_yahoo_downloader_uses_daily_unadjusted_history_with_actions_and_exclusive_end(self):
        session_time = datetime(2026, 1, 2, tzinfo=ZoneInfo("America/New_York"))

        class FakeFrame:
            def iterrows(self):
                yield session_time, {
                    "Open": 100.0, "High": 102.0, "Low": 99.0, "Close": 101.0,
                    "Adj Close": 100.5, "Volume": 12_345, "Dividends": 0.25,
                    "Stock Splits": 0.0,
                }

        class FakeTicker:
            def __init__(self, symbol):
                self.symbol = symbol

            def history(self, **kwargs):
                captured.update({"symbol": self.symbol, **kwargs})
                return FakeFrame()

        captured = {}
        fake_yfinance = SimpleNamespace(
            __version__="test-yfinance",
            Ticker=FakeTicker,
        )
        with patch.dict(sys.modules, {"yfinance": fake_yfinance}):
            rows, version = download_yahoo_daily_history("AAPL", date(2026, 1, 1), date(2026, 1, 3))

        self.assertEqual(version, "test-yfinance")
        self.assertEqual(rows[0]["candle_date"], "2026-01-02")
        self.assertEqual(rows[0]["adjusted_close"], 100.5)
        self.assertEqual(rows[0]["dividends"], 0.25)
        self.assertEqual(captured["symbol"], "AAPL")
        self.assertEqual(captured["start"], "2026-01-01")
        self.assertEqual(captured["end"], "2026-01-04")
        self.assertEqual(captured["interval"], "1d")
        self.assertFalse(captured["auto_adjust"])
        self.assertTrue(captured["actions"])
        self.assertFalse(captured["repair"])
        self.assertEqual(captured["timeout"], 15)

    def test_historical_dataset_is_immutable_versioned_and_retrievable(self):
        rows = normalize_daily_candles("AAPL", self.historical_rows())
        start = date.fromisoformat(rows[0]["candle_date"])
        end = date.fromisoformat(rows[-1]["candle_date"])
        dataset_id = save_historical_dataset(
            "AAPL", start, end, rows, fetched_at=datetime(2026, 12, 8, tzinfo=timezone.utc),
            yfinance_version="test-mock", db_path=self.db_path,
        )
        first = get_historical_dataset(dataset_id, self.db_path)
        changed_rows = [dict(row) for row in rows]
        changed_rows[-1]["close"] += 1
        new_id = save_historical_dataset(
            "AAPL", start, end, changed_rows, fetched_at=datetime(2026, 12, 9, tzinfo=timezone.utc),
            yfinance_version="test-mock", db_path=self.db_path,
        )
        self.assertNotEqual(dataset_id, new_id)
        self.assertEqual(get_historical_dataset(dataset_id, self.db_path)["candles"][-1]["close"], rows[-1]["close"])
        self.assertEqual(first["dataset"]["timeframe"], "1d")
        self.assertEqual(first["dataset"]["source_timezone"], "America/New_York")

    def test_history_load_caches_and_reuses_without_a_second_provider_call(self):
        start = date(2026, 1, 2)
        end = date(2026, 1, 8)
        rows = self.historical_rows(start, count=7)
        calls = []

        def downloader(symbol, requested_start, requested_end):
            calls.append((symbol, requested_start, requested_end))
            return rows, "test-mock"

        now = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        first = load_historical_data(
            "AAPL", start, end, db_path=self.db_path, now=now, downloader=downloader
        )
        second = load_historical_data(
            "AAPL", start, end, db_path=self.db_path, now=now, downloader=downloader
        )
        self.assertFalse(first["cache_hit"])
        self.assertTrue(second["cache_hit"])
        self.assertEqual(first["dataset"]["dataset_id"], second["dataset"]["dataset_id"])
        self.assertEqual(len(calls), 1)

    def test_history_refresh_falls_back_to_saved_data_on_empty_or_unavailable_provider(self):
        start = date(2026, 1, 2)
        end = date(2026, 1, 8)
        rows = self.historical_rows(start, count=7)
        now = datetime(2026, 1, 10, 12, tzinfo=timezone.utc)
        load_historical_data(
            "AAPL", start, end, db_path=self.db_path, now=now,
            downloader=lambda *_: (rows, "test-mock"),
        )
        fallback = load_historical_data(
            "AAPL", start, end, refresh=True, db_path=self.db_path, now=now,
            downloader=lambda *_: ([], "test-mock"),
        )
        self.assertTrue(fallback["stale"])
        self.assertEqual(len(fallback["candles"]), 7)
        partial_fallback = load_historical_data(
            "AAPL", start - timedelta(days=1), end + timedelta(days=1), refresh=True,
            db_path=self.db_path, now=now,
            downloader=lambda *_: (_ for _ in ()).throw(OSError("offline")),
        )
        self.assertTrue(partial_fallback["stale"])
        self.assertEqual(len(partial_fallback["candles"]), 7)
        with self.assertRaises(HistoricalProviderUnavailable):
            load_historical_data(
                "MSFT", start, end, db_path=self.db_path, now=now,
                downloader=lambda *_: (_ for _ in ()).throw(OSError("offline")),
            )

    @staticmethod
    def trading_candles(closes):
        dates = date(2025, 1, 1)
        opens = list(closes)
        if len(opens) > 5:
            opens[5] = 13
        if len(opens) > 8:
            opens[8] = 16
        rows = []
        for index, close in enumerate(closes):
            open_price = opens[index]
            rows.append({
                "candle_date": (dates + timedelta(days=index)).isoformat(),
                "open": float(open_price),
                "high": float(max(open_price, close) + 1),
                "low": float(min(open_price, close) - 0.5),
                "close": float(close),
                "complete": True,
            })
        return rows

    def test_backtest_uses_next_open_and_whole_share_cash_accounting(self):
        candles = self.trading_candles([3, 2, 1, 2, 3, 4, 3, 2, 1])
        result = simulate_sma_backtest(
            candles, initial_cash_cents=1_000_000, short_window=2, long_window=3
        )
        self.assertEqual([order["status"] for order in result["orders"]], ["filled", "filled"])
        buy, sell = result["orders"]
        self.assertEqual(buy["signal_date"], candles[4]["candle_date"])
        self.assertEqual(buy["fill_date"], candles[5]["candle_date"])
        self.assertEqual(buy["fill_price_cents"], 1300)
        self.assertEqual(buy["quantity"], 769)
        self.assertGreaterEqual(buy["cash_after_cents"], 0)
        self.assertEqual(sell["signal_date"], candles[7]["candle_date"])
        self.assertEqual(sell["fill_date"], candles[8]["candle_date"])
        self.assertEqual(sell["fill_price_cents"], 1600)
        self.assertEqual(result["summary"]["realized_pnl_cents"], 230_700)
        self.assertEqual(result["summary"]["cash_balance_cents"], 1_230_700)
        self.assertEqual(result["summary"]["shares_held"], 0)
        self.assertEqual(result["summary"]["trade_count"], 1)
        self.assertTrue(result["hypothetical"])

    def test_backtest_rejects_insufficient_cash_and_never_goes_negative(self):
        candles = self.trading_candles([3, 2, 1, 2, 3, 4])
        result = simulate_sma_backtest(
            candles, initial_cash_cents=100, short_window=2, long_window=3
        )
        self.assertEqual(result["orders"][0]["status"], "rejected")
        self.assertEqual(result["orders"][0]["quantity"], 0)
        self.assertGreaterEqual(result["summary"]["cash_balance_cents"], 0)
        with self.assertRaisesRegex(ValueError, "Initial cash cents"):
            simulate_sma_backtest(candles, initial_cash_cents=0)

    def test_backtest_leaves_final_signal_pending_and_open_position_marked(self):
        buy_pending = simulate_sma_backtest(
            self.trading_candles([3, 2, 1, 2, 3]), short_window=2, long_window=3
        )
        self.assertEqual(buy_pending["orders"][-1]["status"], "pending")
        self.assertEqual(buy_pending["summary"]["shares_held"], 0)
        self.assertEqual(buy_pending["summary"]["pending_order_count"], 1)

        sell_pending = simulate_sma_backtest(
            self.trading_candles([3, 2, 1, 2, 3, 4, 3, 2]), short_window=2, long_window=3
        )
        self.assertEqual(sell_pending["orders"][-1]["side"], "sell")
        self.assertEqual(sell_pending["orders"][-1]["status"], "pending")
        self.assertGreater(sell_pending["summary"]["shares_held"], 0)
        self.assertEqual(
            sell_pending["summary"]["total_equity_cents"],
            sell_pending["summary"]["cash_balance_cents"] + sell_pending["summary"]["position_market_value_cents"],
        )

    def test_backtest_is_repeatable_and_excludes_incomplete_or_invalid_bars(self):
        candles = self.trading_candles([3, 2, 1, 2, 3, 4, 3, 2, 1])
        first = simulate_sma_backtest(candles, short_window=2, long_window=3)
        second = simulate_sma_backtest(candles, short_window=2, long_window=3)
        self.assertEqual(first, second)
        incomplete = [dict(row) for row in candles]
        incomplete[0]["complete"] = False
        with self.assertRaisesRegex(ValueError, "completed daily candles"):
            simulate_sma_backtest(incomplete, short_window=2, long_window=3)


if __name__ == "__main__":
    unittest.main()
