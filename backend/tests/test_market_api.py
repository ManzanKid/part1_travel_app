"""Route-contract tests with mocked historical provider and backtest controllers."""

import asyncio
from datetime import date
import importlib
import unittest
from unittest.mock import patch

from fastapi import HTTPException


class TestMarketAnalysisRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = importlib.import_module("main")

    def test_history_load_route_forwards_range_and_returns_controller_payload(self):
        payload = {"dataset": {"symbol": "AAPL"}, "candles": [], "cache_hit": False}
        request = self.main.MarketHistoryLoad(
            symbol="AAPL", start_date=date(2026, 1, 1), end_date=date(2026, 6, 30), refresh=True
        )
        with patch("main.load_market_history", return_value=payload) as loader:
            result = asyncio.run(self.main.api_load_market_history(request))
        self.assertEqual(result, payload)
        loader.assert_called_once_with("AAPL", date(2026, 1, 1), date(2026, 6, 30), True)

    def test_history_load_route_returns_service_unavailable_without_cached_data(self):
        request = self.main.MarketHistoryLoad(symbol="MSFT")
        with patch("main.load_market_history", side_effect=self.main.HistoricalProviderUnavailable("offline")):
            with self.assertRaises(HTTPException) as error:
                asyncio.run(self.main.api_load_market_history(request))
        self.assertEqual(error.exception.status_code, 503)
        self.assertIn("offline", error.exception.detail)

    def test_backtest_route_forwards_account_assumptions_and_dataset_id(self):
        payload = {"hypothetical": True, "orders": [], "trades": []}
        request = self.main.MarketBacktestRequest(
            symbol="AAPL", dataset_id="d" * 64,
            start_date=date(2026, 1, 1), end_date=date(2026, 6, 30),
            initial_cash_cents=1_000_000, commission_bps=0, slippage_bps=0,
        )
        with patch("main.run_market_backtest", return_value=payload) as runner:
            result = self.main.api_run_market_backtest(request)
        self.assertEqual(result, payload)
        runner.assert_called_once_with(
            "AAPL", "d" * 64, "2026-01-01", "2026-06-30",
            initial_cash_cents=1_000_000, commission_bps=0, slippage_bps=0,
        )


if __name__ == "__main__":
    unittest.main()
