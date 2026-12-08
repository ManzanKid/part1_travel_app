"""Deterministic market-data tests; all records use isolated temporary SQLite files."""

import asyncio
import importlib
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
from starlette.websockets import WebSocketDisconnect

from models.database import create_tables
from models.market_data import (
    CANDLE_INTERVAL,
    get_candles,
    get_observations,
    get_replay_events,
    ingest_observation,
    normalize_yahoo_quote,
)
from services.market_stream_service import YahooMarketStream


class TestMarketDataStorage(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        self.db_path = Path(handle.name)
        handle.close()
        connection = sqlite3.connect(self.db_path)
        connection.execute("PRAGMA foreign_keys = ON")
        create_tables(connection)
        connection.close()
        self.minute = 1_735_689_600

    def tearDown(self):
        self.db_path.unlink(missing_ok=True)

    def quote(self, seconds, price, day_volume=None, last_size=None, symbol="AAPL"):
        return {
            "symbol": symbol,
            "source_timestamp": self.minute + seconds,
            "price": price,
            "currency": "USD",
            "exchange": "NMS",
            "market_hours": 2,
            "day_volume": day_volume,
            "last_size": last_size,
        }

    def ingest(self, quote, now_offset=50, received_seconds=None):
        received_at = None
        if received_seconds is not None:
            received_at = f"2025-01-01T00:00:{received_seconds:02d}.000Z"
        return ingest_observation(
            quote,
            self.db_path,
            now_epoch=self.minute + now_offset,
            received_at=received_at,
        )

    def scalar(self, sql, values=()):
        connection = sqlite3.connect(self.db_path)
        try:
            return connection.execute(sql, values).fetchone()[0]
        finally:
            connection.close()

    def test_one_minute_ohlc_and_cumulative_volume_are_built_from_source_order(self):
        # A late baseline is retained for volume math but cannot create or revise its old candle.
        self.ingest(self.quote(-10, 98.0, 1000), now_offset=30)
        self.ingest(self.quote(5, 100.0, 1004), received_seconds=5)
        self.ingest(self.quote(20, 103.0, 1010), received_seconds=20)
        self.ingest(self.quote(40, 99.0, 1012), received_seconds=40)

        candles = get_candles("AAPL", db_path=self.db_path, now_epoch=self.minute + 50)
        self.assertEqual(len(candles), 1)
        candle = candles[0]
        self.assertEqual(candle["interval"], CANDLE_INTERVAL)
        self.assertEqual((candle["open"], candle["high"], candle["low"], candle["close"]), (100.0, 103.0, 99.0, 99.0))
        self.assertEqual(candle["volume"], 12)
        self.assertEqual(candle["volume_status"], "complete")
        self.assertFalse(candle["complete"])

    def test_duplicate_observation_is_counted_without_extra_revision_or_candle(self):
        quote = self.quote(10, 101.25, 500)
        first = self.ingest(quote, received_seconds=10)
        duplicate = self.ingest(quote, received_seconds=11)

        self.assertFalse(first["duplicate"])
        self.assertTrue(duplicate["duplicate"])
        self.assertEqual(duplicate["observation"]["duplicate_count"], 1)
        self.assertEqual(duplicate["observation"]["revision"], 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_observations"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_observation_revisions"), 1)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_candles"), 1)

    def test_changed_quote_with_same_provider_timestamp_is_a_traceable_revision(self):
        first = self.ingest(self.quote(12, 100.0, 500), received_seconds=12)
        second = self.ingest(self.quote(12, 102.0, 503), received_seconds=13)

        self.assertEqual(first["observation"]["revision"], 1)
        self.assertEqual(second["observation"]["revision"], 2)
        self.assertEqual(second["candle"]["revision"], 2)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_observation_revisions"), 2)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_candle_revisions"), 2)
        revisions = get_replay_events("AAPL", db_path=self.db_path)
        self.assertEqual([event["revision"] for event in revisions], [1, 2])
        self.assertEqual([event["candle"]["close"] for event in revisions], [100.0, 102.0])

    def test_out_of_order_tick_recalculates_only_an_open_bar_in_source_order(self):
        self.ingest(self.quote(35, 110.0, 500), now_offset=45, received_seconds=35)
        late_to_arrive = self.ingest(self.quote(20, 105.0, 490), now_offset=45, received_seconds=36)

        self.assertTrue(late_to_arrive["out_of_order"])
        self.assertFalse(late_to_arrive["late"])
        candle = get_candles("AAPL", db_path=self.db_path, now_epoch=self.minute + 45)[0]
        self.assertEqual((candle["open"], candle["high"], candle["low"], candle["close"]), (105.0, 110.0, 105.0, 110.0))
        observation = next(row for row in get_observations("AAPL", db_path=self.db_path) if row["source_timestamp"] == self.minute + 20)
        self.assertEqual(observation["out_of_order"], 1)

    def test_completed_candle_is_finalized_and_late_ticks_are_audited_not_applied(self):
        self.ingest(self.quote(10, 100.0, 500), now_offset=30, received_seconds=10)
        completed = get_candles(
            "AAPL", db_path=self.db_path, now_epoch=self.minute + 60
        )[0]
        self.assertTrue(completed["complete"])
        completed_revision = completed["revision"]

        late = self.ingest(self.quote(20, 120.0, 510), now_offset=61, received_seconds=21)
        after = get_candles("AAPL", db_path=self.db_path, now_epoch=self.minute + 62)[0]

        self.assertTrue(late["late"])
        self.assertFalse(late["candle"] and late["candle"]["close"] == 120.0)
        self.assertTrue(after["complete"])
        self.assertEqual(after["revision"], completed_revision)
        self.assertEqual((after["high"], after["close"]), (100.0, 100.0))
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_observations WHERE is_late=1"), 1)

    def test_out_of_order_cumulative_volume_gap_is_left_partial_not_filled(self):
        self.ingest(self.quote(-20, 100.0, 1000), now_offset=40)
        self.ingest(self.quote(45, 101.0, 1010), now_offset=48)
        self.ingest(self.quote(55, 102.0, 1014), now_offset=58)
        self.ingest(self.quote(50, 101.5, 1012), now_offset=58)
        candle = get_candles("AAPL", db_path=self.db_path, now_epoch=self.minute + 58)[0]
        self.assertEqual(candle["volume_status"], "partial")
        self.assertIsNotNone(candle["volume"])
        self.assertLess(candle["volume"], 14)

    def test_malformed_provider_values_and_unsupported_symbols_are_rejected(self):
        malformed = [
            {"id": "AAPL", "time": "bad", "price": 10},
            {"id": "AAPL", "time": self.minute, "price": float("nan")},
            {"id": "AAPL", "time": self.minute, "price": -1},
            {"id": "UNKNOWN", "time": self.minute, "price": 10},
            {"id": "AAPL", "time": self.minute + 1000, "price": 10},
            {"id": "AAPL", "time": self.minute, "price": 10, "error": "decode failed"},
        ]
        for message in malformed:
            with self.subTest(message=message):
                with self.assertRaises(ValueError):
                    normalize_yahoo_quote(message, received_epoch=self.minute + 5)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_observations"), 0)

    def test_persisted_reads_and_replay_keep_receipt_order_and_source_times(self):
        self.ingest(self.quote(30, 103.0, 510), now_offset=50, received_seconds=30)
        self.ingest(self.quote(10, 99.0, 505), now_offset=50, received_seconds=31)
        observations = get_observations("AAPL", limit=10, db_path=self.db_path)
        events = get_replay_events("AAPL", limit=10, db_path=self.db_path)

        self.assertEqual(len(observations), 2)
        self.assertEqual([event["received_at"] for event in events], [
            "2025-01-01T00:00:30.000Z", "2025-01-01T00:00:31.000Z",
        ])
        self.assertEqual([event["source_timestamp"] for event in events], [
            self.minute + 30, self.minute + 10,
        ])
        self.assertTrue(events[0]["candle_applied"])
        self.assertTrue(events[1]["candle_applied"])
        # A finalized-bar event is retained in replay with its own receipt time and snapshot.
        get_candles("AAPL", db_path=self.db_path, now_epoch=self.minute + 60)
        completed_events = get_replay_events("AAPL", limit=10, db_path=self.db_path)
        self.assertIn("candle_completed", [event["kind"] for event in completed_events])

    def test_revised_observation_after_completion_does_not_revise_the_bar(self):
        first = self.ingest(self.quote(15, 101.0, 500), now_offset=40)
        completed = get_candles("AAPL", db_path=self.db_path, now_epoch=self.minute + 60)[0]
        revised = self.ingest(self.quote(15, 120.0, 520), now_offset=61)
        after = get_candles("AAPL", db_path=self.db_path, now_epoch=self.minute + 62)[0]

        self.assertEqual(revised["observation"]["revision"], 2)
        self.assertTrue(revised["late"])
        self.assertTrue(after["complete"])
        self.assertEqual(after["revision"], completed["revision"])
        self.assertEqual(after["close"], 101.0)
        self.assertEqual(self.scalar("SELECT COUNT(*) FROM market_observation_revisions"), 2)


class TestYahooStreamService(unittest.TestCase):
    def setUp(self):
        handle = tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False)
        self.db_path = Path(handle.name)
        handle.close()
        connection = sqlite3.connect(self.db_path)
        create_tables(connection)
        connection.close()
        self.stream = YahooMarketStream(enabled=False, db_path=self.db_path)

    def tearDown(self):
        self.db_path.unlink(missing_ok=True)

    def test_disabled_feed_reports_disconnected_and_manages_local_subscribers(self):
        async def exercise():
            await self.stream.start()
            queue = await self.stream.subscribe("AAPL")
            initial = await queue.get()
            self.assertEqual(initial["status"], "disconnected")
            self.assertFalse(initial["connected"])
            self.stream.unsubscribe("AAPL", queue)
            self.assertFalse(self.stream._queues.get("AAPL"))
            await self.stream.stop()

        asyncio.run(exercise())

    def test_valid_decoded_quote_is_saved_and_published_to_websocket_queue(self):
        async def exercise():
            queue = await self.stream.subscribe("AAPL")
            await queue.get()  # initial status
            source_timestamp = int(time.time())
            await self.stream._on_yahoo_message({
                "id": "AAPL",
                "time": str(source_timestamp),
                "price": 101.5,
                "currency": "USD",
                "exchange": "NMS",
                "market_hours": 2,
                "day_volume": "5000",
            })
            event = await queue.get()
            self.assertEqual(event["type"], "quote")
            self.assertEqual(event["observation"]["price"], 101.5)
            self.assertIsNotNone(event["candle"])
            self.assertEqual(event["indicator"]["time"], event["candle"]["time"])
            self.assertTrue(event["indicator"]["provisional"])
            self.assertEqual(event["status"]["status"], "disconnected")
            self.assertEqual(len(get_observations("AAPL", db_path=self.db_path)), 1)

        asyncio.run(exercise())

    def test_watchdog_publishes_final_indicator_when_one_minute_candle_completes(self):
        completed = {
            "symbol": "AAPL", "time": 1_700_000_040, "candle_start": 1_700_000_040,
            "complete": True, "revision": 2,
        }
        indicator = {
            "time": completed["time"], "complete": True,
            "sma_short": 101.0, "sma_long": 100.0, "signal": "bullish",
        }

        async def stop_after_first_tick(_delay):
            self.stream._stopping = True

        async def exercise():
            queue = await self.stream.subscribe("AAPL")
            await queue.get()  # initial status
            with patch("services.market_stream_service.finalize_due_candles", return_value=[completed]), patch.object(
                self.stream, "_latest_indicator", return_value=indicator
            ) as indicator_for, patch("services.market_stream_service.asyncio.sleep", side_effect=stop_after_first_tick):
                await self.stream._watchdog()
            event = await queue.get()
            self.assertEqual(event["type"], "candle_completed")
            self.assertEqual(event["candle"], completed)
            self.assertEqual(event["indicator"], indicator)
            indicator_for.assert_called_once_with("AAPL", completed["candle_start"])

        asyncio.run(exercise())

    def test_fastapi_websocket_route_sends_status_and_cleans_up_disconnected_client(self):
        class FakeWebSocket:
            def __init__(self):
                self.query_params = {"symbol": "AAPL"}
                self.accepted = False
                self.events = []

            async def accept(self):
                self.accepted = True

            async def send_json(self, event):
                self.events.append(event)
                raise WebSocketDisconnect(code=1000)

        with patch.dict(os.environ, {"EXPEDIA_LITE_DB_PATH": str(self.db_path)}):
            main = importlib.import_module("main")
        fake_socket = FakeWebSocket()

        async def exercise():
            with patch.object(main, "market_stream", self.stream):
                await main.websocket_market(fake_socket)

        asyncio.run(exercise())
        self.assertTrue(fake_socket.accepted)
        self.assertEqual(fake_socket.events[0]["type"], "status")
        self.assertEqual(fake_socket.events[0]["symbol"], "AAPL")
        self.assertFalse(self.stream._queues.get("AAPL"))

    def test_market_rest_routes_return_saved_data_and_reject_unsupported_symbols(self):
        with patch.dict(os.environ, {"EXPEDIA_LITE_DB_PATH": str(self.db_path)}):
            main = importlib.import_module("main")
        symbols = main.api_market_symbols()
        self.assertIn("AAPL", symbols["symbols"])
        self.assertIn("MSFT", symbols["symbols"])

        with patch("controllers.market_controller.read_candles", return_value=[]), patch(
            "controllers.market_controller.read_observations", return_value=[]
        ), patch("controllers.market_controller.read_replay_events", return_value=[]):
            self.assertEqual(main.api_market_candles("AAPL", 10)["count"], 0)
            self.assertEqual(main.api_market_observations("AAPL", 10)["count"], 0)
            self.assertEqual(main.api_market_replay("AAPL", 10)["count"], 0)

        with self.assertRaises(HTTPException) as error:
            main.api_market_candles("UNKNOWN", 10)
        self.assertEqual(error.exception.status_code, 422)

    def test_upstream_connection_failure_retries_without_crashing_service(self):
        class FailingWebSocket:
            def __init__(self, verbose=False):
                self.closed = False

            async def subscribe(self, _symbols):
                raise OSError("network unavailable")

            async def close(self):
                self.closed = True

        stream = YahooMarketStream(enabled=True, db_path=self.db_path)

        async def finish_retry(_delay):
            stream._stopping = True

        async def exercise():
            with patch("yfinance.AsyncWebSocket", FailingWebSocket), patch(
                "services.market_stream_service.asyncio.sleep", side_effect=finish_retry
            ):
                await stream._run_upstream()
            self.assertEqual(stream.connection_state, "disconnected")
            self.assertIn("network unavailable", stream._last_error)
            self.assertEqual(len(get_observations("AAPL", db_path=self.db_path)), 0)

        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
