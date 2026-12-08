# Assignment 4.2 — Verification and Manual Browser Checks

## Automated results

All backend and browser automation in this section used temporary SQLite paths or mocked provider/API responses. No Yahoo daily-history request, OpenRouter call, or brokerage request was made. The browser fixture is explicitly labeled **Playwright fixture (not Yahoo market data)** in the response payload and **Automated test fixture — these candles are not real historical market data** in the page.

| Check | Actual command/environment | Result |
|---|---|---|
| Full backend regression suite | From `backend/`: `env PYTHONPATH=.:/private/tmp/part41-market-venv/lib/python3.13/site-packages EXPEDIA_LITE_DB_PATH=/private/tmp/part42-backend-tests-final.sqlite MARKET_FEED_ENABLED=false /private/tmp/part41-market-venv/bin/python -m unittest discover -s tests -v` | **96 passed, 0 failed.** Python 3.13.9, temporary DB path. Yahoo feed disabled; external LLM calls are mocked by the existing tests. |
| Frontend unit tests | From `frontend/`: `env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 /opt/anaconda3/bin/node --test tests/*.test.mjs` | **5 passed, 0 failed.** Existing PausePath timing/safety rules remain covered. |
| Browser tests | From `frontend/`: `env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 PLAYWRIGHT_CHANNEL=chrome /opt/anaconda3/bin/node node_modules/playwright/cli.js test --workers=1` | **4 passed, 0 failed** in local Chrome. Covered fixture history load, SMA checkbox selection, chart and crossover sections, mock backtest summary/orders/trades, no-data state, HTTP 503 messaging, stale-cache labeling, Live/Replay/Historical switching, and a 390-pixel viewport. All market endpoints were intercepted. |
| Production frontend build | From `frontend/`: `env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 /opt/anaconda3/bin/node node_modules/vite/bin/vite.js build --outDir /private/tmp/part42-vite-build --emptyOutDir` | **Passed**; Vite transformed 30 modules and wrote production assets under `/private/tmp/part42-vite-build`. It emitted the existing Vite config-loader warning. |

The direct Node commands above preserve this workspace's documented Anaconda SQLite library workaround. The browser run also printed non-failing `NO_COLOR`/`FORCE_COLOR` notices and the existing Vite config-loader warning. An initial browser run found a strict-mode locator ambiguity; the assertion was narrowed and the final two browser tests passed. Chart auto-sizing also generated repeated `ResizeObserver` warnings in that run; chart dimensions are now measured explicitly and charts are recreated when switching out of Historical mode. The final browser run had no repeated ResizeObserver warnings.

The GitHub Actions workflow was added but was not triggered because this work was not pushed. It uses mocked browser endpoints, a temporary runner DB, `MARKET_FEED_ENABLED=false`, and no credentials. A clean clone was not made in this already modified workspace.

## Independent numeric checks

These expected values are calculated from hand-checkable input, not by calling the same moving-average routine for expected and actual values:

- Closes `1, 2, ..., 20` have SMA 20 = `(1 + 20) / 2` = **10.5** on candle 20. SMA 20 is undefined at candle 19.
- Closes `1, 2, ..., 50` have SMA 50 = `(1 + 50) / 2` = **25.5** on candle 50. SMA 50 is undefined at candle 49.
- For closes `1, 2, ..., 60`, the final SMA 20 is the average of `41...60` = **50.5**; final SMA 50 is the average of `11...60` = **35.5**.
- The backend compares batch and rolling/incremental outputs on the same chronological fixture. On closes `[3, 2, 1, 2, 3, 4, 3, 2, 1]`, windows 2/3 produce a bullish crossover on **2025-01-05** and a bearish crossover on **2025-01-08**. The backend test asserts these dates and both implementations' row values/signals.
- In the next-open account test, $10,000 buys `floor(10000 / 13)` = **769 shares** at the next candle open of $13. The later bearish signal fills at the next open of $16, so zero-fee realized P&L is `769 × ($16 − $13)` = **$2,307.00**, and ending cash/equity is **$12,307.00**. The tests also check nonnegative cash, order dates/status, trade count, pending final signals, and repeatability.

## Test coverage added

Backend tests cover SMA warm-up and independent values; batch/incremental agreement; both crossover directions; provisional incomplete bars; completed live-bar indicator publication; duplicate and out-of-order input rejection; revised-candle rebuilds; daily provider row, timestamp/session-date, and range validation; the yfinance request options using a fake provider; immutable datasets; 24-hour cache reuse; empty/outage fallback including partial overlapping cache; next-open fills; whole-share cash accounting; insufficient funds; final pending orders/open positions; deterministic reruns; invalid/incomplete bars; and mocked FastAPI route dispatch/error handling. Tests use temporary SQLite files and downloader mocks.

The four Playwright tests exercise the Vue workflow in Chrome with mocked endpoints. They validate controls and visible output but do not verify a real Yahoo response, financial performance, or manual user experience.

## Manual browser and data checks — student completion required

The fields below are intentionally blank. Record only what you observe in your own browser and local database.

| Check | Expected behavior | Observed result | Pass / fail | Evidence (screen/DB observation) |
|---|---|---|---|---|
| Load AAPL daily history | FastAPI obtains Yahoo candles or shows a clear provider-unavailable message. No sample prices are presented as Yahoo history. |  |  |  |
| Inspect saved AAPL dataset | SQLite contains a `1d` dataset with symbol/source/timezone/range/retrieval metadata and ordered daily OHLCV rows. `1m` stream tables remain separate. |  |  |  |
| Reopen cached history | A matching saved range loads without another provider request unless Refresh is selected. |  |  |  |
| View SMA 20/50 | Each line appears only after its full warm-up; toggles affect visibility; finalized crossover markers/history agree with displayed values. |  |  |  |
| Run AAPL paper backtest | It uses completed daily data, signals at close, next selected candle open fills, and clearly labeled hypothetical results. |  |  |  |
| Repeat identical backtest | The saved run ID/results are unchanged for the same dataset, range, and assumptions. |  |  |  |
| Load MSFT history and run | Symbol changes fetch/read the matching MSFT daily dataset and do not reuse AAPL results. |  |  |  |
| Provider unavailable with cached data | The page identifies cached data as stale and states that refresh failed. |  |  |  |
| Provider unavailable without cached data | The page shows a clear error and remains usable; no prices are fabricated. |  |  |  |
| Switch Live / Historical / Replay | The live one-minute chart, historical daily chart, and recorded replay remain distinct and usable. |  |  |  |

## Known limitations

No live Yahoo daily request was made during automated verification, so provider availability, received row count, current Yahoo values, and any saved live dataset have not been observed here. Yahoo can revise or delay data. The chart and simulator use the saved dataset snapshot and do not reinvest dividends or model splits as account actions. The simulator omits taxes, borrow/financing, market impact, partial fills, and execution latency. Its results are hypothetical and do not predict future performance. The student should record actual browser and SQLite observations above before writing `report.md`.
