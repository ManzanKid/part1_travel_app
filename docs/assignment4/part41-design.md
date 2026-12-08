# Assignment 4.1 — Market Workstation Design

## Scope

Market Pulse is a separate view in the existing Vue application. It does not replace Expedia Lite or PausePath. The initial symbol list is AAPL and MSFT. The first supported interval is one minute. There are no order, portfolio, brokerage, recommendation, or simulated-price features.

The chart starts empty. It displays only observations received from Yahoo Finance and persisted by the backend. Closed markets, network restrictions, or Yahoo outages can leave it empty or stale.

## Architecture and data flow

```text
Yahoo Finance WebSocket
  → yfinance.AsyncWebSocket in the FastAPI lifespan task
  → decoded quote validation and market-data service
  → market_observations + revision audit + market_candles in SQLite
  → FastAPI /ws/market?symbol=AAPL
  → Vite /ws proxy
  → Vue MarketDashboard.vue
  → TradingView Lightweight Charts 5.3 candlestick + volume histogram
```

FastAPI also serves saved candles, current observation versions, replay events, symbol metadata, status, and audit counts. The frontend never accesses SQLite. Browser clients subscribe to one validated symbol; the backend keeps a single upstream stream subscribed to the configured supported symbols and fans out events. Slow browser queues are cleared and receive a `resync_required` event so the frontend reloads saved candles.

The FastAPI lifespan starts and stops the market-stream task and its watchdog. The watchdog finalizes elapsed candles and broadcasts status. The stream starts by default; set `MARKET_FEED_ENABLED=false` in `.env` to run offline. Upstream failures update status and retry with a bounded exponential delay. The browser reconnects to the local WebSocket with a bounded delay. A connected Yahoo socket with no recent quote is shown as Stale; the display does not convert frequent UI refreshes into a newer source timestamp.

## Chart library

`lightweight-charts` 5.3.0 was chosen because it provides native interactive candlestick and histogram series with small integration surface. The implementation imports `CandlestickSeries`, `HistogramSeries`, and `createChart`, then uses the version 5 `chart.addSeries(SeriesDefinition, options)` API. It does not use the older `addCandlestickSeries()` API. Candlesticks receive Unix-second UTC times; the histogram omits volume values that are unavailable instead of drawing zero bars. The library's TradingView attribution logo is enabled and the interface links to TradingView.

References: [Lightweight Charts 5.3 API and getting started](https://tradingview.github.io/lightweight-charts/docs/5.3), [series types](https://tradingview.github.io/lightweight-charts/docs/series-types), and [time-zone behavior](https://tradingview.github.io/lightweight-charts/docs/5.2/time-zones). The chart library formats its time axis from the UTC timestamps passed to it; source and receipt times in the dashboard are explicitly labeled UTC.

## Yahoo source and provider fields

The backend uses the installed `yfinance==1.8.0` async client. Its public example creates `yf.AsyncWebSocket()`, subscribes to one or more symbols, and calls `listen(message_handler)`. Decoded messages include provider fields such as `id`, `price`, `time`, `day_volume`, and `last_size`. The application accepts only finite positive prices, valid supported symbols, plausible source timestamps, and non-negative volume values. Malformed or unsupported messages are ignored and logged without storing raw encoded payloads.

References: [yfinance AsyncWebSocket example](https://github.com/ranaroussi/yfinance/blob/main/doc/source/reference/examples/live_async.py), [AsyncWebSocket reference](https://ranaroussi.github.io/yfinance/reference/api/yfinance.AsyncWebSocket.html), and [yfinance project notes](https://github.com/ranaroussi/yfinance#readme). yfinance is an independent open-source project using Yahoo's public interfaces; Yahoo does not endorse it. Yahoo data availability and terms can change. No Yahoo API key is needed by this demo.

## SQLite schema

The schema is created by the existing `initialize_database()` path. It adds only market-specific tables and indexes:

| Table | Purpose |
|---|---|
| `market_observations` | Current provider observation version, identity, source and receipt timestamps, price, available volume fields, revision, duplicate count, out-of-order flag, and late flag. |
| `market_observation_revisions` | Each changed version of an observation, its receipt time, volume-delta method, whether it changed a candle, and the resulting candle snapshot when applicable. Exact duplicate receipts only increment `duplicate_count`. |
| `market_candles` | Current one-minute OHLC, available volume, volume quality, completion state, revision, source, and update time. |
| `market_candle_revisions` | Snapshots for each candle change and the later completion transition. |

The market tables have no foreign keys to hotel, traveler, booking, or PausePath tables. SQLite transactions keep each quote, its revision record, and the resulting candle update together.

## Candle and identity rules

- The candle key is `(symbol, '1m', candle_start)`, with `candle_start` equal to the Unix source timestamp rounded down to a UTC minute.
- Open is the earliest accepted source-time price in that minute. High and low are the extrema. Close is the latest accepted source-time price. When a source second is repeated with different content, that identity is a new revision and its latest value replaces the previous version before an open candle is recalculated.
- The provider does not supply a unique trade ID in the decoded quote. Observation identity is therefore the hash of `(source, symbol, source_timestamp-to-the-second)`. Two distinct trades for one symbol during the same provider second cannot be distinguished from a revision by this source format; the later changed payload is recorded as a revision. The database preserves each such revision so the ambiguity is visible.
- An exact repeat of all stored quote fields for the same identity increments `duplicate_count`; it does not add another observation revision or candle.
- If a new source timestamp is older than the latest timestamp already seen, it is marked out of order. Events within the current open minute are re-sorted by source timestamp and can revise that open bar.
- When the source-minute has elapsed, the watchdog (at most about five seconds later) or a REST read marks the candle complete and records the completion revision. A quote for an elapsed minute is kept in the observation audit with `is_late=1`, but it does not modify that completed candle. A later revision to a completed quote is also audited without changing the bar.

## Volume rules

Yahoo's `day_volume` is cumulative. The service calculates non-negative differences between source-ordered cumulative values only when the gap is at most 60 seconds. A gap, missing value, or reset is not filled. If cumulative volume is absent, a positive provider `last_size` is recorded as the available size. A candle may therefore have `volume_status` of `complete`, `partial`, or `unavailable`. The chart leaves unavailable bars blank; when the latest candle is partial or unavailable, the dashboard says so. A partial sum is identified as partial and does not claim to be a complete bar total.

This rule favors visible missingness over assigning a long-gap cumulative total to an arbitrary minute. If Yahoo sends only sparse or no observations, volume may be blank even when price bars exist.

## Live status and timing

Every saved observation has both its Yahoo source timestamp and backend receipt timestamp. The frontend computes source age from the source timestamp, updates the age label every second, and does not alter that timestamp. Status categories are Connecting, Connected, Disconnected, Stale, and Replay. A stale label can mean the feed is connected while Yahoo has not published a recent quote; that can happen outside a market session. A disconnected upstream does not delete saved data or prevent Replay.

The initial implementation does not backfill history from HTTP endpoints. It records bars only while a valid Yahoo WebSocket message is received. Prices and bars may be delayed, missing, revised, or unavailable and should be treated as coursework display data, not a trading signal.

## Replay

`GET /api/market/replay` returns persisted observation revisions and candle-completion events in receive order, with the original source time and receipt time. The Vue Replay mode can play, pause, step, and restart that event sequence. The display is explicitly labeled Recorded data and uses status Replay. Candle snapshots from each accepted event rebuild the chart as the recorded sequence advances. Replay works without a Yahoo connection and is never presented as proof that the current feed works.

## API

| Method and path | Purpose |
|---|---|
| `GET /api/market/symbols` | Supported symbols, source, and interval. |
| `GET /api/market/candles?symbol=AAPL&limit=500` | Saved one-minute candle snapshots. Limit is 1–1000. |
| `GET /api/market/observations?symbol=AAPL&limit=200` | Current observation versions and audit flags. Limit is 1–1000. |
| `GET /api/market/replay?symbol=AAPL&limit=500` | Received-order observation revisions and completion snapshots. Limit is 1–2000. |
| `GET /api/market/status?symbol=AAPL` | Stream status, latest quote, source age, and audit summary. |
| `GET /api/market/summary?symbol=AAPL` | Counts of unique observations, duplicates, late/out-of-order events, and candles. |
| `WS /ws/market?symbol=AAPL` | Local stream of status, valid quote, and candle events. |

Unknown symbols and invalid limits are rejected. FastAPI handles client disconnects; each queue is removed in the route's `finally` block.

## Install, initialize, and run

From a clean checkout, follow the root README's Clone and install steps. In short, create a Python virtual environment, install `backend/requirements.txt`, run `npm ci` in `frontend/`, and copy `.env.example` only if `.env` does not exist. The backend database and market tables initialize when FastAPI starts; no market API key or separate migration command is required.

Start the backend in terminal one:

```bash
cd backend
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

Start the frontend in terminal two:

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173/` and select Market Workstation. The frontend proxies `/api` HTTP and `/ws` WebSocket requests to FastAPI.

On the documented Anaconda Node setup, run Vite directly if the npm wrapper fails:

```bash
cd frontend
env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 /opt/anaconda3/bin/node node_modules/vite/bin/vite.js --host 127.0.0.1
```

See [part41-verification.md](part41-verification.md) for the temporary-database test command and live/manual verification sheet.
