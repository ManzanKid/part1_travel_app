# Expedia Lite, PausePath, and Market Workstation

Expedia Lite is a Vue frontend with a FastAPI/Python backend. Part 1 implemented CSV-based hotel search. Part 2 adds SQLite persistence, simulated booking, booking history, and booking CRUD operations.

## Clone and install

Prerequisites: Python 3.9 or newer, Node.js 20.19+ or 22.12+, and npm. From the folder where you keep projects:

The clone command assumes the `assignment4-part1` branch has been published to `origin`.

```bash
git clone --branch assignment4-part1 https://github.com/ManzanKid/part1_travel_app.git expedia-lite
cd expedia-lite
python3 -m venv backend/.venv
source backend/.venv/bin/activate
python -m pip install -r backend/requirements.txt
deactivate
cd frontend
npm ci
cd ..
test -f .env || cp .env.example .env
```

The Python and JavaScript dependencies are declared in `backend/requirements.txt` and `frontend/package-lock.json`. Geoapify and OpenRouter keys are optional for startup. The static PausePath exercises, crisis page, and default mocked recommendations work without credentials. Add keys to `.env` only for endpoints that need them; `.env` is ignored by Git.

## Part 1

Part 1 provides:

- A hotel-name search field and Search button.
- Vue frontend requests sent to FastAPI.
- Hotel and trip data loaded from `hotels.csv` and `trips.csv`.
- Hotel and trip records connected using `hotel_id`.
- Matching stays displayed in a table.
- A clear message when no matching hotel is found.

The exact submitted Part 1 checkpoint is preserved in Git history.

## Part 2

Part 2 adds SQLite persistence and booking CRUD functionality.

The four supplied CSV files are used to seed SQLite the first time the database is created:

- `hotels.csv`
- `trips.csv`
- `users.csv`
- `bookings.csv`

After the initial seed, application reads and writes use SQLite instead of reloading the starter CSV files.

The Vue frontend allows a demo traveler to:

- Search for available hotel stays.
- Create a simulated booking.
- View booking history.
- Cancel a booking while keeping the record in history.
- Delete a test booking.

The backend uses an MVC-style structure:

- `models/database.py` manages the SQLite schema and initial seed.
- `controllers/database_controller.py` handles search and booking CRUD operations.
- `main.py` provides the FastAPI routes used by the Vue frontend.
- The Vue frontend acts as the View.

## Run the backend

From the project root:

```bash
cd backend
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

## Run the frontend

From the project root, use another terminal:

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173/`.

## Geoapify Configuration

The Geoapify API key is stored in the `.env` file in the
project root, alongside `frontend/` and `backend/`.

The backend uses `python-dotenv` to load this configuration.

The `.env` file is excluded from Git to protect the API key.

After adding or changing the API key in `.env`, restart the
FastAPI backend so it loads the updated configuration.

The `/api/health` endpoint reports whether the key is configured
without displaying the key itself.

This configuration check does not make a Geoapify API request.

## Saved hotel assistant (Assignment 2 Part 2)

The chatbot answers questions using locally saved hotels and their simulated `demo_hotel_nights` records. Its backend flow asks the configured OpenRouter model for one bounded SELECT, validates and runs that query against SQLite in read-only mode, and makes a second model request with only the retrieved records and server-computed stay totals. The assistant does not create or change bookings.

Add an OpenRouter API key to the ignored project-root `.env` file:

```dotenv
OPENROUTER_API_KEY=your_key_here
OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free
```

`OPENROUTER_MODEL` is optional and can be changed when free model availability changes. Restart FastAPI after changing `.env`. The API key is used only by the backend and is never returned to the browser. No additional packages are required for the assistant.

The endpoint is `POST /api/chatbot/ask` with JSON `{ "question": "Which saved hotel is cheapest?" }`. Its response includes an answer and a bounded verification trace with the question, proposed SQL, validation result, retrieved rows, and generated answer. All room counts and prices shown by the assistant are simulated classroom data.

See [the RAG research and security notes](docs/assignment2-part2-research.md) and [the early chatbot mockup](docs/assignment2-part2-chatbot-mockup.svg).

## PausePath (Assignment 3.3)

PausePath is a separate coursework prototype available from the application switcher. Expedia Lite stays available in its own view. PausePath is for **fictional scenarios only**; it is not therapy, diagnosis, crisis monitoring, or a real mental health support service.

PausePath provides two fixed activities:

- **4–6 breathing:** six cycles of a four-second inhale and six-second exhale (60 seconds at the intended pace).
- **STOP:** Stop, Take a step back, Observe what is happening internally and externally, Proceed mindfully (about 60 seconds at the intended pace).

The timer starts when the first instruction is shown. Pause time, time viewing crisis information, and time while the browser tab is inactive are excluded. The tab automatically pauses an exercise when it becomes inactive. Pause, Resume, Stop / Leave, and Crisis information controls are available without an LLM request. Reduced motion is supported; the instructions and countdown do not rely on animation.

Saving a session requires clicking **Save this session to history**. A fictional scenario and suggestion are not stored unless **Save this fictional exchange to history** was checked before requesting the optional suggestion. Saved sessions and conversations can be reviewed and deleted. The home screen identifies the last saved activity and offers a user-initiated repeat. PausePath uses separate `pausepath_sessions`, `pausepath_chat_threads`, `pausepath_chat_messages`, and `pausepath_preferences` tables; it does not store PausePath data in hotel tables.

**Crisis information is static and does not depend on the backend or model.** In the United States, call or text 988 for crisis support, or call 911 for immediate emergencies. PausePath does not monitor users or provide emergency assistance. Its limited phrase check is incomplete, can miss or overflag wording, and does not determine anyone's risk.

The optional **Help me choose** feature accepts a fictional scenario of up to 160 characters. Peer testing uses a deterministic mock by default, so opening the page or requesting a suggestion does not make an OpenRouter request. Live PausePath evaluation requires the operator to explicitly set `PAUSEPATH_LIVE_MODEL_TESTING=true` in `.env` and restart FastAPI. Only a configured `:free` model is accepted. A backend process allows at most 50 live PausePath recommendation calls; further requests use the deterministic mock until the backend is restarted. Failed provider attempts count toward the limit.

The optional **Use my saved preferences and activity history** checkbox is off by default. When checked, the live recommendation receives only the Simpler view setting and up to five recent saved session skill/status pairs. It never receives saved fictional conversation text. Saving the current fictional exchange is a separate opt-in. The backend accepts only `breathing` or `stop`; it cannot provide instructions or diagnoses, change the fixed steps or timing, choose for the user, or start an exercise. The user can ignore the suggestion and choose either activity directly. The timed exercise does not initiate or depend on a model request.

### Run PausePath

Start the backend in one terminal:

```bash
cd backend
source .venv/bin/activate
uvicorn main:app --reload --port 8000
```

Start the frontend in another terminal:

```bash
cd frontend
npm run dev
```

Open `http://localhost:5173/`; PausePath opens first. Use the application switcher to return to Expedia Lite. The static exercises, crisis-information screen, and peer-testing mock do not require OpenRouter configuration. The hotel RAG chatbot keeps its existing OpenRouter integration; `PAUSEPATH_LIVE_MODEL_TESTING` controls PausePath recommendations only.

On a compatible Node/npm installation, use `npm run dev` as shown above. This workspace's Anaconda `npm` wrapper currently drops a required dynamic-library override; to launch Vite here without changing or installing packages, run from `frontend/`:

```bash
env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 /opt/anaconda3/bin/node node_modules/vite/bin/vite.js --host 127.0.0.1
```

### Test PausePath and Expedia Lite

Backend tests use temporary databases and mocked model responses. No test sends a live OpenRouter request. To keep the application's ignored database separate when FastAPI routes are imported by the tests, use a disposable database path:

```bash
cd backend
source .venv/bin/activate
EXPEDIA_LITE_DB_PATH=/private/tmp/pausepath-test.sqlite MARKET_FEED_ENABLED=false python -m unittest discover -s tests -v
```

Frontend deterministic timing-rule tests and the production build commands are:

```bash
cd frontend
npm test
npm run build
```

On this workspace's Anaconda Node setup, the equivalent checks that passed were run directly through Node to keep the one-process library override:

```bash
cd frontend
env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 /opt/anaconda3/bin/node --test
env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 /opt/anaconda3/bin/node node_modules/vite/bin/vite.js build --outDir /private/tmp/pausepath-vite-build
```

No additional package is required for PausePath. Complete the student-only browser checks in [the Assignment 3.3 evaluation sheet](docs/assignment3/part33-evaluation.md) and fill its manual observations yourself. The separate [process evidence](docs/assignment3/part33-process-evidence.md) records a real setup failure and the verified workaround. Keep `report.md` for your short report after manual verification.

## Market Workstation (Assignment 4.1)

Market Pulse is a separate view in the application switcher. It supports AAPL and MSFT and uses Yahoo Finance through `yfinance.AsyncWebSocket`. The backend keeps one Yahoo connection, stores validated observations in separate `market_*` SQLite tables, builds one-minute candles, and forwards selected-symbol events over `ws://127.0.0.1:8000/ws/market`. Vite proxies `/ws` to FastAPI. Lightweight Charts 5.3.0 renders candlesticks and a volume histogram.

Market prices are not simulated. The initial chart has no sample values and can remain empty when Yahoo sends no observations, including while the market is closed. The interface distinguishes Connecting, Connected, Disconnected, Stale, and Replay, and shows source and backend receipt timestamps. Replay uses saved events and is visibly marked as recorded data; it does not verify a current live feed. The workstation is a classroom data display and does not place trades or connect to a brokerage.

The backend creates the market tables automatically when FastAPI initializes the database. No market API key is required. Install `yfinance==1.8.0` with the other backend packages using `pip install -r backend/requirements.txt`; install `lightweight-charts==5.3.0` from the locked frontend dependencies with `npm ci`. Set `MARKET_FEED_ENABLED=false` in `.env` to run the app without opening the Yahoo connection. It defaults to `true` when unset. Automated checks use mocked market messages and a temporary SQLite path; set the feed flag to false so the suite never attempts a provider connection.

Useful local endpoints:

- `GET /api/market/symbols` lists supported symbols and the candle interval.
- `GET /api/market/candles?symbol=AAPL&limit=500` returns saved bars.
- `GET /api/market/observations?symbol=AAPL&limit=200` returns current observation versions and audit metadata.
- `GET /api/market/replay?symbol=AAPL&limit=500` returns received-order observation revisions and completed-candle events.
- `GET /api/market/status?symbol=AAPL` reports upstream status and source-data age.
- `GET /api/market/summary?symbol=AAPL` reports local audit counts.
- `WS /ws/market?symbol=AAPL` streams quote, status, and candle events to the browser.

For practical SQLite inspection and expected-versus-observed manual checks, see the [Assignment 4.1 verification sheet](docs/assignment4/part41-verification.md). The architecture, revision rules, volume handling, replay behavior, and startup instructions are in the [Assignment 4.1 design](docs/assignment4/part41-design.md). Keep `report.md` for the short report after manual verification.
