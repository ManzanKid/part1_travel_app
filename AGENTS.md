# Expedia Lite Agent Instructions

## Project

Expedia Lite is a local Vue + FastAPI application.

Part 1 implemented hotel search from CSV files.

Part 2 adds:

- SQLite persistence.
- Demo traveler selection.
- Simulated booking creation.
- Booking history.
- Booking cancellation while retaining the record.
- Booking deletion.
- MVC-style backend organization.
- Assignment 4.1 market streaming, storage, and replay in separate tables.

## Architecture

### View

The Vue frontend is in `frontend/`.

It communicates with the backend through HTTP requests and must not access SQLite directly.

### FastAPI

`backend/main.py` defines the API routes.

### Controller

`backend/controllers/database_controller.py` handles search and booking CRUD operations.

### Model

`backend/models/database.py` manages:

- SQLite connections.
- Database schema.
- Initial CSV seeding.
- Persistent application data.

## Data

The supplied starter files are:

- `hotels.csv`
- `trips.csv`
- `users.csv`
- `bookings.csv`

Use the CSV files only to seed SQLite when the database is first created.

Do not reload the CSV files on every startup because that would restore deleted records or duplicate starter data.

Preserve existing IDs and generate unique IDs for new bookings.

## Dependencies

Follow:

CHECK → TAKE ACTION → VERIFY

before adding dependencies.

Do not install `sqlite3` without first checking whether the selected Python interpreter already provides it.

## Verification

Part 2 must be verified through the frontend.

Check:

- Successful hotel search.
- Booking creation.
- Booking history.
- Booking cancellation.
- Persistence after browser refresh.
- Persistence after frontend/backend restart.
- Booking deletion.
- Persistence of deletion.

Record actual observed results in `report.md`.

## Git

Preserve the Part 1 checkpoint.

Part 2 was developed on the `part2-sqlite-crud` feature branch. Assignment 3.2 work was developed on `assignment3-part2`; Assignment 3.3 work is on `assignment3-part3`. Do not commit or push Assignment 3.3 until the student has reviewed and manually verified it.

Assignment 4.1 market-workstation work is developed on `assignment4-part1`. Preserve Expedia Lite and PausePath behavior and their regression tests. Do not commit or push Assignment 4.1 until the student has reviewed the running application and explicitly asks.

## Assignment 3.2 — PausePath

PausePath is a separate Vue view and FastAPI/SQLite feature. Keep Expedia Lite search, map, booking, local hotel storage, and existing tests working. PausePath records use only `pausepath_sessions`, `pausepath_chat_threads`, `pausepath_chat_messages`, and `pausepath_preferences`; do not put PausePath records in hotel, trip, traveler, or booking tables.

PausePath is a coursework prototype for fictional scenarios only. It is not therapy, diagnosis, crisis monitoring, or a real mental health support service. Do not use real personal scenarios in tests. Keep Crisis information static and available from every PausePath screen without backend, model, or detection dependencies. It must explain that the app does not monitor or provide emergency assistance and list U.S. call/text 988 and immediate-emergency 911 information. Any phrase matching is incomplete and must not be presented as a reliable distress or clinical-risk detector.

The timed skill scripts are fixed in the frontend: six 4-second inhale / 6-second exhale cycles, and STOP in this order: Stop; Take a step back; Observe what is happening internally and externally; Proceed mindfully. A timer starts with the first displayed instruction, excludes pauses, and pauses on tab inactivity. Do not put an LLM request in the exercise path. Users can pause, resume, stop/leave, and reach Crisis information at all times.

Sessions and fictional conversations are saved only after explicit user action/consent. The optional recommendation can select only `breathing` or `stop`; it cannot generate exercise instructions or diagnoses, control timing, hide safety information, override the user's choice, or start an exercise. Use only the configured free model, with no paid fallback. Tests must mock model calls and use temporary SQLite databases.

### Assignment 3.2 verification commands

From `backend/`, activate `.venv` and run `EXPEDIA_LITE_DB_PATH=/private/tmp/pausepath-test.sqlite python -m unittest discover -s tests -v` to keep route-import initialization away from the application's database. From `frontend/`, run `npm test` for deterministic skill-rule tests and `npm run build` for the Vue production build. Do not install dependencies without user approval; `sqlite3` is part of Python's standard library.

On this workspace's Anaconda Node runtime, the npm `/usr/bin/env node` wrapper currently loses the temporary dynamic-library override. The direct Node/Vite equivalents that were verified are listed in the PausePath section of `README.md`; use a compatible Node/npm runtime for the standard commands elsewhere.

## Assignment 4.1 — Market Data and Dashboard

Market Pulse is a separate Vue application view. Preserve Expedia Lite, PausePath, and their tests. The market backend uses `yfinance.AsyncWebSocket`, FastAPI HTTP/WebSocket endpoints, and separate `market_*` SQLite tables. Use one-minute bars. Never seed the dashboard with made-up market prices or describe mocked tests/replay as proof of a live Yahoo connection.

Only accept symbols listed in `models.market_data.ALLOWED_SYMBOLS`. Validate provider quotes before writing them. The provider timestamp and backend receipt time are different facts; store and display both. Keep quote revision history and candle revision history. Exact repeats increment the duplicate count without adding a new event. A changed quote with the same symbol and provider-second identity creates a new revision. Reorder observations by source timestamp when building an open bar. Retain out-of-order or late quotes for audit, but do not change a completed candle. State the provider's second-level identity limitation in the design notes.

Use the provider's cumulative `day_volume` differences only when the observations are source-ordered, non-decreasing, and no more than one minute apart. Use `last_size` only when cumulative volume is absent. Mark volume partial or unavailable when an interval cannot be measured; do not fill gaps with fabricated values. Mark bars complete only after the one-minute interval has elapsed. Store replay events and present them as recorded data, never as a current live feed.

The FastAPI lifespan owns the upstream connection and closes its tasks and local clients on shutdown. Handle failed upstream connects and disconnected browser sockets without terminating the app. Tests must use temporary SQLite files and mocked `AsyncWebSocket` clients; automated tests must not contact Yahoo. A separate bounded manual check may be used to confirm an actual Yahoo message and must record whether a real observation was saved. Do not read or print `.env` secrets. Do not place trades, connect to brokerage accounts, or add trading/AI execution behavior.

Create `docs/assignment4/part41-design.md` and `docs/assignment4/part41-verification.md`. Keep all manual observation cells blank until the student personally checks the browser. Update `README.md`, `AGENTS.md`, and `AI-USE.md` accurately. Do not overwrite `report.md`, commit, or push while the student is preparing Assignment 4.1 observations.

Record expected and observed browser/database behavior in `docs/assignment3/part32-verification.md`. Leave observed results blank until the student personally tests the application. Record test/build failures accurately and distinguish mocked tests from live model requests.

## Assignment 3.3 — Integration, Evaluation, and Demonstration

Preserve the existing PausePath redesign, fixed exercise rules, crisis access, OpenRouter integration, SQLite data, and all Expedia Lite features. Do not rewrite the application or overwrite `report.md` while the student is preparing manual observations.

Saved session history and the Simpler view preference remain local and consent-based. Personalization context may be sent to a recommendation only after the user selects its opt-in checkbox; send only the Simpler view setting and up to five saved skill/status pairs. Never send saved conversation text as personalization context.

Peer-testing recommendations are deterministic mocks by default. Live PausePath model testing requires `PAUSEPATH_LIVE_MODEL_TESTING=true`, a configured model ending in `:free`, and is limited to 50 attempts per running backend process. After that limit the recommendation endpoint returns to mocks. Automated tests must mock every model response and use temporary databases; do not make live requests during tests.

Create and maintain `docs/assignment3/part33-evaluation.md` with at least 15 fictional scenarios. Record observed results only for checks actually run; leave manual observation fields empty for the student. Keep live-model result slots separate and blank until approved, manually run, and recorded. Document real failures and corrections in `docs/assignment3/part33-process-evidence.md` without inventing successful results.

For Assignment 3.3 verification, run the full backend `unittest` suite with `EXPEDIA_LITE_DB_PATH` pointed to a temporary SQLite file, frontend tests, and a production build. The Node workaround is documented in `README.md`. Do not commit or push without the student's later instruction.

## Assignment 4.2 — Indicators, Paper Trading, and Backtesting

Assignment 4.2 work is on `assignment4-part2`. Preserve the separate Expedia Lite, PausePath, and Assignment 4.1 Market Pulse workflows. Do not overwrite `report.md`, commit, or push while the student is preparing manual observations.

Historical candles are fetched only by FastAPI with the existing `yfinance==1.8.0` dependency. Support only the existing AAPL/MSFT allowlist; validate date order, completed sessions, OHLCV values, and chronology before storing. Keep immutable, content-fingerprinted `1d` Yahoo datasets separate from the `1m` stream tables. Reuse cached data, report stale fallback clearly, and never label test fixtures or mocked API responses as real Yahoo history.

SMA values come from canonical saved closes. Do not generate values before each full window. Rebuild indicators after revisions or late events so rolling state does not become stale. Incomplete live candles may have provisional values but must not produce finalized signals or trades. A bullish signal is SMA 20 crossing from at/below SMA 50 to above; bearish is the reverse.

The simulator is strictly hypothetical: no broker integration, real orders, margin, or short sales. Use whole shares, nonnegative cash, explicit commission/slippage assumptions, completed daily candles, and next in-range candle open fills. Document pending final signals and avoid lookahead. Keep account results and UI labels explicitly paper/simulated.

Backend tests must use temporary SQLite databases and mocked Yahoo/provider calls. Frontend unit tests must remain. Playwright browser tests use mocked endpoints and clearly labeled fixtures; they must not make live Yahoo/OpenRouter calls. Run the complete backend suite, frontend unit tests, browser tests, and production build. CI sets `MARKET_FEED_ENABLED=false` and uses a runner-temporary database. Leave manual browser-observation fields blank until the student checks them.
