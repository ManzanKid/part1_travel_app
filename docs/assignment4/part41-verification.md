# Assignment 4.1 — Verification

Branch: `assignment4-part1`  
Date started: December 8, 2026

Automated market tests use temporary SQLite databases and mocked Yahoo WebSocket clients. They do not make provider calls. Browser observations are intentionally blank for the student to complete. Mocked tests and Replay are not evidence that the live Yahoo feed works.

## Expected versus observed

| Check | Expected result | Observed automated result | Automated status | Manual browser observation (student) |
|---|---|---|---|---|
| Yahoo Finance live stream connection | Backend connects to Yahoo or reports a clear disconnected state and retries safely. | Mocked upstream failure reports `disconnected`, keeps the service alive, and records no observation. A bounded 16-second live check at 2026-12-08 05:54 UTC connected to Yahoo; status was `stale` because no quote arrived. | Partial — connection observed; no quote during this short, overnight check. | |
| Live price updates at FastAPI | A valid Yahoo quote is validated, stored with source and backend receipt times, and made available to the local WebSocket. | Mocked decoded quote is stored in a temporary SQLite DB and placed on the stream's client queue. | Pass — mocked only. | |
| FastAPI WebSocket updates in Vue | Browser connects through Vite, receives status/quote events, and cleans up after disconnect. | Direct FastAPI route test sends initial status and removes a fake disconnected client. A read-only local check also received a FastAPI status event through Vite's `/ws` proxy. Production bundle compiles; Vue rendering and user interaction remain for the browser check. | Partial — route and proxy status event passed; browser pending. | |
| Candlestick and volume changes | One-minute bars show source-ordered OHLC. Volume appears only when supported by measured provider values. | Temporary-DB tests cover OHLC, cumulative-volume deltas, partial volume after gaps, and completed bars. | Pass — mocked observations only. | |
| Source timestamps and data age | UI displays provider source time, backend receipt time, and age based on source time. | Backend stores separate source/receipt values; frontend builds with the age display and stale-state updates. No browser observation yet. | Partial — storage/build passed; browser pending. | |
| SQLite rows from genuine live observations | Real provider quotes create matching `market_observations`, revision, and candle rows. | No genuine quote arrived during the bounded check. The isolated temp DB had 0 `market_observations` rows and 0 `market_candles` rows. The project's application database was not used. | Not observed — no quote was received. | |
| Replay of recorded observations | Saved observations replay in recorded receive order with source and receipt times and are labeled Replay. | Temporary-DB test checks receive order, retains out-of-order source timestamps, and returns candle-completion events. | Pass — automated storage/replay only. | |
| Yahoo unavailable or disconnected | Dashboard displays Disconnected/Stale without crashing; saved replay remains available. | Mocked connect failure and disabled-feed status tests pass. UI behavior remains a manual check. | Partial — backend mock passed; browser pending. | |
| Duplicate, revision, and out-of-order handling | Exact repeats do not make duplicate bars; changed same-identity messages are traceable revisions; late observations cannot change a completed bar. | Tests verify duplicate counts, observation/candle revision audit records, open-bar source ordering, late-event audit, and no completed-bar mutation. | Pass — automated temporary-DB checks. | |

## Automated results

Automated checks ran on 2026-12-08. Backend tests used a disposable SQLite path and disabled the live feed; frontend tests/build used the documented Node workaround.

The pre-existing `backend/.venv` points to an unavailable CommandLineTools Python 3.9 executable, so it was left untouched. Backend checks and the review server used an isolated Python 3.13 environment in `/private/tmp/part41-market-venv`.

| Check | Actual result |
|---|---|
| Market backend tests | 14 passed, using mocked provider data and temporary SQLite databases. |
| Full backend regression suite (Expedia Lite + PausePath + market) | 78 passed, 0 failed with `unittest discover`. Temporary SQLite path used and Yahoo feed disabled. |
| Frontend tests | 5 passed, 0 failed (`node --test`). |
| Production build | Passed with Vite 8.3.5. Vite emitted its existing CommonJS/ESM config-loader warning. |
| Python compile check | Passed for the changed backend modules. |
| Live Yahoo WebSocket messages observed | No quote arrived in the 16-second check. Yahoo connection was observed; dashboard state was `stale`. |
| Real observations written to SQLite | 0 observations and 0 candles in the isolated live-check database; no project database writes. |

## Live-feed check record

No credentials are needed for the Yahoo feed. Any future bounded live check should use a temporary database, never the project's normal `expedia_lite.db`. Record whether the socket connected, whether a valid quote message arrived, how long it was observed, and whether that quote created an observation/candle row in the temporary DB. A socket handshake without a quote is not a received market observation. This check confirmed a connection but received no quote; a quiet feed while the market is closed does not establish quote delivery.

| Date/time (UTC) | Result | Genuine quote received? | Temporary DB observation/candle row count | Manual note |
|---|---|---|---|---|
| 2026-12-08 05:53–05:54 UTC | Yahoo WebSocket connected; status was `stale`; no connection error. An earlier sandbox-only attempt failed DNS resolution, then the bounded network-permitted check connected. This was about 00:54 ET, outside regular U.S. market hours. | No | 0 observations / 0 candles | No application DB used. No claim of live quote delivery. |

## Inspect messages and SQLite rows without credentials

The backend does not log API keys or Yahoo's encoded transport message. It exposes the validated quote fields, source time, receipt time, revision, duplicate count, and audit flags:

```bash
curl -s 'http://127.0.0.1:8000/api/market/observations?symbol=AAPL&limit=20' | python -m json.tool
curl -s 'http://127.0.0.1:8000/api/market/candles?symbol=AAPL&limit=20' | python -m json.tool
curl -s 'http://127.0.0.1:8000/api/market/replay?symbol=AAPL&limit=20' | python -m json.tool
```

To inspect the corresponding default database records, use Python's built-in SQLite module from `backend/`:

```bash
python - <<'PY'
from models.database import get_connection

db = get_connection()
try:
    for table, query in (
        ("observations", """SELECT observation_id, symbol, source_timestamp,
             first_received_at, last_received_at, price, day_volume, last_size,
             revision, duplicate_count, out_of_order, is_late
             FROM market_observations ORDER BY last_received_at DESC LIMIT 20"""),
        ("candles", """SELECT symbol, candle_interval, candle_start, open, high,
             low, close, volume, volume_status, is_complete, revision, updated_at
             FROM market_candles ORDER BY candle_start DESC LIMIT 20"""),
    ):
        print(table)
        for row in db.execute(query):
            print(dict(row))
finally:
    db.close()
PY
```

For a non-default DB, set `EXPEDIA_LITE_DB_PATH` to that database path before launching FastAPI and before running the inspection script. Do not print `.env` or add credentials to shell commands.

## Manual checks for the student

1. Start both servers using the README commands and open the Market Workstation from the app switcher.
2. Observe Yahoo status before, during, and outside active market hours. Confirm quote age uses the displayed source timestamp.
3. When real quotes arrive, compare a dashboard update to `/api/market/observations` and the matching `market_observations` and `market_candles` rows.
4. Use Replay to step and play through recorded rows. Confirm timestamps and order, and confirm the status says Replay.
5. Disconnect or disable the upstream feed and confirm saved data/replay remain usable and the dashboard shows the failure state.
6. Verify mobile layout, chart labels, OHLC values, partial/missing-volume labels, keyboard focus, and selection of AAPL/MSFT.
7. Switch back to Expedia Lite and PausePath and smoke-check their existing search, booking, map, local-storage, and safety controls.
