"""Maintain the Yahoo Finance stream and fan updates out to local WebSocket clients."""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
from collections import defaultdict
from datetime import datetime, timezone

from models.market_data import (
    ALLOWED_SYMBOLS,
    SOURCE_NAME,
    finalize_due_candles,
    get_candles,
    get_latest_observation,
    ingest_observation,
    market_data_summary,
    normalize_yahoo_quote,
    utc_iso,
    validate_symbol,
)
from models.market_indicators import calculate_indicators_incremental


logger = logging.getLogger(__name__)
STALE_AFTER_SECONDS = 90
CLIENT_QUEUE_SIZE = 200


def _make_resilient_yahoo_client(yfinance, manager):
    """Adapt yfinance 1.8's AsyncWebSocket so a clean close also reconnects."""

    class ResilientAsyncWebSocket(yfinance.AsyncWebSocket):
        def __init__(self):
            super().__init__(verbose=False)
            self._last_subscribed_socket = None

        async def _connect(self):
            state = getattr(self._ws, "state", None)
            if self._ws is not None and (
                getattr(state, "name", "") == "CLOSED"
                or getattr(self._ws, "close_code", None) is not None
            ):
                self._ws = None
            await super()._connect()
            manager._connected = True
            manager.connection_state = "connected"
            await manager._broadcast_status()

        async def subscribe(self, symbols):
            await super().subscribe(symbols)
            self._last_subscribed_socket = self._ws

        async def _reset_heartbeat(self):
            task = self._heartbeat_task
            self._heartbeat_task = None
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

        async def listen(self, message_handler=None):
            retry_delay = 2
            while not manager._stopping:
                try:
                    await self._connect()
                    if self._ws is not self._last_subscribed_socket:
                        await self._ws.send(json.dumps({"subscribe": sorted(self._subscriptions)}))
                        self._last_subscribed_socket = self._ws
                    if self._heartbeat_task is None or self._heartbeat_task.done():
                        self._heartbeat_task = asyncio.create_task(self._periodic_subscribe())

                    while True:
                        raw_message = await self._ws.recv()
                        wrapper = json.loads(raw_message)
                        quote = self._decode_message(wrapper.get("message", ""))
                        if message_handler is not None:
                            try:
                                if inspect.iscoroutinefunction(message_handler):
                                    await message_handler(quote)
                                else:
                                    message_handler(quote)
                            except asyncio.CancelledError:
                                raise
                            except Exception:
                                logger.exception("Yahoo quote handler failed; continuing the stream")
                        retry_delay = 2
                except (KeyboardInterrupt, asyncio.CancelledError):
                    await self.close()
                    raise
                except Exception as error:
                    manager._connected = False
                    manager.connection_state = "disconnected"
                    manager._last_error = manager._safe_error(error)
                    await manager._broadcast_status()
                    await self._reset_heartbeat()
                    if self._ws is not None:
                        try:
                            await self._ws.close()
                        except Exception:
                            logger.debug("Yahoo socket close raised during retry", exc_info=True)
                    self._ws = None
                    self._last_subscribed_socket = None
                    if manager._stopping:
                        break
                    await asyncio.sleep(retry_delay)
                    retry_delay = min(retry_delay * 2, 30)

    return ResilientAsyncWebSocket()


class YahooMarketStream:
    def __init__(self, enabled=None, db_path=None):
        configured = os.environ.get("MARKET_FEED_ENABLED", "true").strip().lower()
        self.enabled = configured not in {"0", "false", "no", "off"} if enabled is None else enabled
        self.db_path = db_path
        self.connection_state = "disconnected"
        self._has_attempted = False
        self._connected = False
        self._last_error = None
        self._upstream = None
        self._run_task = None
        self._watchdog_task = None
        self._stopping = False
        self._queues = defaultdict(set)
        self._latest = {}

    async def start(self):
        if not self.enabled or self._run_task is not None:
            return
        self._stopping = False
        self._run_task = asyncio.create_task(self._run_upstream(), name="yahoo-market-stream")
        self._watchdog_task = asyncio.create_task(self._watchdog(), name="market-stale-watchdog")

    async def stop(self):
        self._stopping = True
        tasks = [task for task in (self._run_task, self._watchdog_task) if task is not None]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._run_task = None
        self._watchdog_task = None
        await self._close_upstream()
        self._connected = False
        self.connection_state = "disconnected"
        await self._broadcast_status()

    async def _close_upstream(self):
        upstream, self._upstream = self._upstream, None
        if upstream is None:
            return
        try:
            await upstream.close()
        except Exception:
            logger.debug("Yahoo stream close raised during shutdown", exc_info=True)

    async def _run_upstream(self):
        retry_delay = 2
        while not self._stopping:
            self._has_attempted = True
            self.connection_state = "connecting"
            self._connected = False
            await self._broadcast_status()
            upstream = None
            connected_at = None
            try:
                import yfinance as yf

                upstream = _make_resilient_yahoo_client(yf, self)
                self._upstream = upstream
                await upstream.subscribe(sorted(ALLOWED_SYMBOLS))
                self._connected = True
                self.connection_state = "connected"
                self._last_error = None
                connected_at = asyncio.get_running_loop().time()
                await self._broadcast_status()
                await upstream.listen(self._on_yahoo_message)
                if not self._stopping:
                    raise ConnectionError("Yahoo listener stopped unexpectedly.")
            except asyncio.CancelledError:
                break
            except Exception as error:
                self._connected = False
                self.connection_state = "disconnected"
                self._last_error = self._safe_error(error)
                if connected_at is not None and asyncio.get_running_loop().time() - connected_at >= 60:
                    retry_delay = 2
                logger.warning("Yahoo market stream is unavailable: %s", self._last_error)
                await self._broadcast_status()
            finally:
                if upstream is not None:
                    try:
                        await upstream.close()
                    except Exception:
                        logger.debug("Yahoo stream close raised after disconnect", exc_info=True)
                if self._upstream is upstream:
                    self._upstream = None
                self._connected = False

            if not self._stopping:
                await asyncio.sleep(retry_delay)
                retry_delay = min(retry_delay * 2, 30)

    async def _on_yahoo_message(self, message):
        received_epoch = int(datetime.now(timezone.utc).timestamp())
        received_at = utc_iso()
        try:
            quote = normalize_yahoo_quote(message, received_epoch=received_epoch)
            result = ingest_observation(
                quote,
                db_path=self.db_path,
                now_epoch=received_epoch,
                received_at=received_at,
            )
        except (TypeError, ValueError) as error:
            logger.warning("Ignored malformed Yahoo market message: %s", self._safe_error(error))
            return
        except Exception as error:
            self._last_error = "A received quote could not be saved to the local database."
            logger.exception("Could not persist a Yahoo quote: %s", self._safe_error(error))
            await self._broadcast_status()
            return

        observation = result["observation"]
        latest = {
            "symbol": quote["symbol"],
            "source": SOURCE_NAME,
            "source_timestamp": quote["source_timestamp"],
            "received_at": observation["last_received_at"],
            "price": quote["price"],
            "currency": quote["currency"],
            "exchange": quote["exchange"],
            "market_hours": quote["market_hours"],
            "revision": observation["revision"],
            "duplicate_count": observation["duplicate_count"],
            "out_of_order": result["out_of_order"],
            "late": result["late"],
        }
        self._latest[quote["symbol"]] = latest
        if result["duplicate"]:
            await self._broadcast_status(quote["symbol"])
            return

        indicator = (
            self._latest_indicator(quote["symbol"], result["candle"]["time"])
            if result["candle"] is not None
            else None
        )

        event = {
            "type": "quote",
            "symbol": quote["symbol"],
            "source": SOURCE_NAME,
            "status": self.status_payload(quote["symbol"]),
            "observation": latest,
            "volume_delta": result["volume_delta"],
            "volume_method": result["volume_method"],
            "candle": result["candle"],
            "indicator": indicator,
            "duplicate": False,
        }
        await self._publish(quote["symbol"], event)

    async def _watchdog(self):
        while not self._stopping:
            try:
                now = int(datetime.now(timezone.utc).timestamp())
                completed = finalize_due_candles(self.db_path, now_epoch=now)
                for candle in completed:
                    indicator = self._latest_indicator(candle["symbol"], candle["candle_start"])
                    await self._publish(candle["symbol"], {
                        "type": "candle_completed",
                        "symbol": candle["symbol"],
                        "candle": candle,
                        "indicator": indicator,
                    })
                await self._broadcast_status()
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                break
            except Exception:
                logger.exception("Market data status check failed")
                await asyncio.sleep(5)

    def _latest_indicator(self, symbol, candle_start=None):
        """Rebuild from canonical stored candles so revisions never leave stale SMA state."""
        try:
            candles = get_candles(symbol, limit=500, db_path=self.db_path)
            rows = calculate_indicators_incremental(candles)["candles"]
            if candle_start is not None:
                match = next((row for row in rows if int(row["time"]) == int(candle_start)), None)
                return match
            return rows[-1] if rows else None
        except Exception:
            logger.exception("Could not calculate live SMA values for %s", symbol)
            return None

    @staticmethod
    def _safe_error(error):
        # Keep error text short and never serialize provider payloads or settings.
        text = " ".join(str(error).split())
        return text[:180] or error.__class__.__name__

    async def _publish(self, symbol, event):
        for queue in tuple(self._queues.get(symbol, ())):
            if queue.full():
                while not queue.empty():
                    try:
                        queue.get_nowait()
                    except asyncio.QueueEmpty:
                        break
                try:
                    queue.put_nowait({"type": "resync_required", "symbol": symbol})
                except asyncio.QueueFull:
                    pass
                continue
            queue.put_nowait(event)

    async def _broadcast_status(self, symbol=None):
        symbols = (symbol,) if symbol else tuple(ALLOWED_SYMBOLS)
        for current_symbol in symbols:
            await self._publish(
                current_symbol,
                {"type": "status", "symbol": current_symbol, **self.status_payload(current_symbol)},
            )

    async def subscribe(self, symbol):
        symbol = validate_symbol(symbol)
        queue = asyncio.Queue(maxsize=CLIENT_QUEUE_SIZE)
        self._queues[symbol].add(queue)
        await queue.put({"type": "status", "symbol": symbol, **self.status_payload(symbol)})
        return queue

    def unsubscribe(self, symbol, queue):
        try:
            normalized = validate_symbol(symbol)
        except ValueError:
            return
        self._queues[normalized].discard(queue)
        if not self._queues[normalized]:
            self._queues.pop(normalized, None)

    def status_payload(self, symbol):
        try:
            symbol = validate_symbol(symbol)
        except ValueError:
            symbol = "AAPL"
        quote = self._latest.get(symbol)
        if quote is None:
            quote = get_latest_observation(symbol, self.db_path)

        source_age_seconds = None
        if quote is not None:
            source_age_seconds = max(
                0,
                int(datetime.now(timezone.utc).timestamp()) - int(quote["source_timestamp"]),
            )

        if not self.enabled:
            status = "disconnected"
        elif self._connected and (source_age_seconds is None or source_age_seconds > STALE_AFTER_SECONDS):
            status = "stale"
        elif self._connected:
            status = "connected"
        elif not self._has_attempted:
            status = "connecting"
        elif self.connection_state == "connecting":
            status = "connecting"
        else:
            status = "disconnected"

        return {
            "status": status,
            "connected": bool(self._connected),
            "source": SOURCE_NAME,
            "source_age_seconds": source_age_seconds,
            "latest": quote,
            "summary": market_data_summary(self.db_path, symbol=symbol),
            "error": self._last_error,
        }


market_stream = YahooMarketStream()
