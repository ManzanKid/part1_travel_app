# AI use disclosure

## Assignment 3.1

OpenAI ChatGPT (GPT-6) was used to interpret the course brief and prepare the early design, report, and wireframe. These were planning artifacts, not results from user or clinical testing.

## Assignment 3.2

OpenAI Codex was used as the coding agent to inspect the Expedia Lite application and Assignment 3.1 materials, implement the PausePath interface/backend/persistence/tests, and update project documentation. The agent environment identified the model family as GPT-6; it did not expose a more specific model or version identifier.

No live OpenRouter calls were made during Assignment 3.2 implementation or automated testing. Backend recommendation tests use mocked outputs. The optional application recommendation is configured for `nvidia/nemotron-3.5-lightning:free` in the current environment, runs only after a user submits a fictional scenario, and accepts only the `breathing` or `stop` skill ID. The backend rejects configured model IDs without the `:free` suffix. No paid model fallback is configured.

All automated PausePath scenarios are fictional. No real personal scenario, API key, or private credential was included in AI-use evidence. Browser behavior and restart persistence remain for the student to verify manually using [the Assignment 3.2 verification sheet](docs/assignment3/part32-verification.md).

See [the detailed Assignment 3.1 AI-use evidence and design revisions](docs/assignment3/part31-ai-evidence.md).

## Assignment 4.1

OpenAI Codex was used to inspect the existing Vue, FastAPI, SQLite, tests, and project instructions, then implement a separate market dashboard, Yahoo Finance WebSocket service, market-only persistence/replay tables, tests, and setup/evidence documentation. The chart uses TradingView Lightweight Charts 5.3.0 with its version 5 `addSeries` API. The backend package is pinned to `yfinance==1.8.0`, whose `AsyncWebSocket` API was inspected before implementation. The exact schema, candle/volume rules, provider limitations, and generated-code areas for the demonstration are described in [the Assignment 4.1 design](docs/assignment4/part41-design.md).

The Yahoo and chart packages were absent during the initial dependency check. They were added because the Assignment 4.1 request requires both. Frontend dependencies were installed from npm; backend packages for verification were installed in a temporary virtual environment, not into the pre-existing broken `backend/.venv`. Tests mock Yahoo messages and write only to temporary SQLite databases. The application feed is configured to connect to Yahoo when the backend runs, but automated test results do not prove live delivery. In a separate bounded 16-second check, the Yahoo WebSocket connected but sent no quote; the temporary live-check database had zero observation and candle rows while the market was closed. See [the verification sheet](docs/assignment4/part41-verification.md) for the result and its limits. No API keys, `.env`, or database file were added to the changes.

## Assignment 3.3

OpenAI Codex (GPT-6 model family) was used to inspect the current repository and implement an opt-in, minimal personalization context for PausePath recommendations; a deterministic mock mode and a 50-call live-evaluation cap; repeat-last personalization copy; automated checks; and Assignment 3.3 setup/evaluation/process documentation. A small generated-code example for the demonstration is the `breathingVisualStyle` computed value in `frontend/src/components/PausePath.vue`: it derives a visual circle scale from the existing elapsed-time value and does not control the timer.

No live OpenRouter request was made for Assignment 3.3. The configured free model was not contacted. Repeatable recommendation tests use mocked responses, and the application defaults to mocked PausePath recommendations unless the backend operator explicitly enables `PAUSEPATH_LIVE_MODEL_TESTING=true`. The backend still rejects non-free model IDs and limits PausePath live calls to 50 attempts per process session. No paid fallback, new package, or private credential was added.

The three proposed live prompts and six result slots are in [the Assignment 3.3 evaluation sheet](docs/assignment3/part33-evaluation.md); all remain blank pending approval and manual live testing. Automated backend, frontend, and build results are recorded there after execution. Browser observations remain blank for the student. A local browser connection was unavailable in this agent session, so no visual or peer evaluation is claimed.

## Assignment 4.2

OpenAI Codex (GPT-6 model family) was used to inspect the existing market dashboard/backend and implement the historical Yahoo daily-data cache, SMA calculations and display, deterministic hypothetical backtest/accounting, automated tests, and Assignment 4.2 documentation. The new Playwright browser tests use mocked HTTP/WebSocket responses and explicitly labeled fixture candles; they do not demonstrate a live Yahoo response. A pinned `@playwright/test` development dependency was added because no browser-test framework was present. No backend dependency, API key, `.env` value, market database, OpenRouter request, or live Yahoo request was added or used for these checks. The app will request Yahoo daily data only after the user selects the historical-load action. Exact test outcomes and their scope are in [the Assignment 4.2 verification sheet](docs/assignment4/part42-verification.md).
