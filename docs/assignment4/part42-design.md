# Assignment 4.2 — Indicators, Paper Trading, and Backtesting Design

## Data path and storage

The Vue `MarketHistoricalAnalysis.vue` component calls FastAPI. The browser never calls Yahoo Finance. `market_history_service.py` requests Yahoo daily history through the already declared `yfinance==1.8.0` package using `Ticker.history(interval="1d", auto_adjust=False, actions=True, repair=False)`. The current symbol allowlist is AAPL and MSFT.

With no dates supplied, FastAPI requests the last 365 calendar days ending yesterday in `America/New_York`. A request may cover up to five years. The service checks for a dataset covering the range that was fetched in the last 24 hours before downloading. A manual refresh skips that fresh-cache shortcut. If Yahoo returns empty data, times out, or fails, an overlapping saved Yahoo dataset may be returned with `stale=true` and a visible warning. If there is no saved data to show, the service returns HTTP 503 with an unavailable-data message. An empty UI never substitutes fabricated prices.

Historical datasets are immutable snapshots in `market_historical_datasets` and `market_historical_candles`; the Part 4.1 observation and candle tables remain the separate `1m` stream store. Dataset metadata includes symbol, timeframe, provider, source timezone, requested and returned ranges, retrieval timestamp, yfinance version, adjustment/action flags, row count, and content SHA-256. Repeated data with the same identity reuses its content-addressed dataset. Refreshed content creates a new dataset version. Saved backtests are keyed by a deterministic hash of dataset identity, symbol, dates, starting cash, commission, and slippage assumptions.

Daily date labels are New York session dates. A source timestamp represents that session date; retrieval timestamps are UTC. Each fetched row is checked for a valid date/timestamp, range, unique chronological date, finite positive OHLC and adjusted close, consistent high/low values, integer nonnegative volume, and valid nonnegative action values. The current yfinance call preserves `Close` and `Open` as Yahoo returns them and separately stores `Adj Close`, dividends, and splits. The indicator and simulator use `Close`/`Open`; the simulation does not reinvest dividends or apply corporate actions. Yahoo can revise history and may split-adjust historical OHLC even with `auto_adjust=False`, so saved results describe the specific stored dataset rather than a permanent market record.

## SMA and crossover rules

For a completed close sequence `C`,

```text
SMA(n, t) = (C[t-n+1] + ... + C[t]) / n
```

SMA 20 is undefined until 20 closes exist; SMA 50 is undefined until 50 closes exist. The batch implementation directly sums each visible trailing slice. The incremental implementation uses rolling queues and sums. Both use the same chronological input contract. If canonical candles are revised or inserted late, the supplied sequence is recalculated from its start rather than keeping potentially stale rolling state. Duplicate and nonchronological input is rejected.

A bullish event requires a prior completed SMA 20 at or below SMA 50 and a current completed SMA 20 above SMA 50. A bearish event is the reverse. Crossovers compare completed bars. The live one-minute service uses the incremental rolling implementation over the canonical stored sequence for each update; recalculating that sequence after quote revisions or late events prevents stale rolling state. The live feed may show SMA values for its current incomplete bar as provisional, but that bar cannot create a finalized signal. A later `candle_completed` event recalculates and emits the final indicator row. The historical display overlays separate SMA 20 and SMA 50 lines and marks finalized crossovers on the daily chart.

## Hypothetical account and fills

The paper simulation starts with 1,000,000 cents ($10,000), holds at most one long position, and never shorts, borrows, or uses leverage. It buys after a bullish crossover only when flat and sells after a bearish crossover only when shares are held. A signal is decided from a completed daily close and fills at the next completed daily candle's open, provided that candle lies inside the selected backtest range. Therefore no order is filled at the close that generated its signal, and a signal on the last selected bar stays pending with no fill.

Cash, prices, and costs are accounted for in integer cents. The simulator floors the affordable quantity to whole shares and checks that notional plus fees cannot exceed cash. Commission and slippage are configurable in basis points at the controller boundary; the initial UI and API defaults are both zero. If later configured, buy slippage raises fill price and sell slippage lowers it. Entry commission is included in position cost basis. Exit commission is deducted from proceeds.

```text
position market value = shares × latest completed close
equity = cash + position market value
unrealized P&L = position market value − position cost basis
realized P&L = net exit proceeds − entry cost basis
return = (ending equity − starting cash) / starting cash
drawdown = (prior peak equity − current equity) / prior peak equity
```

The equity curve records cash, shares, close, market value, cost basis, realized/unrealized P&L, total equity, and drawdown per selected session. Orders record the signal date, fill date/price, quantity, cash, and outcome; completed trades record entry/exit, quantity, and realized P&L. A rejected buy for insufficient cash does not make cash negative. Repeating a run with identical dataset and assumptions returns the saved deterministic result.

## User interface and limits

The existing Market Pulse dashboard keeps its live and replay modes. Historical analysis is a separate mode with symbol/date controls, explicit loading/refresh actions, cache/stale/error states, dataset provenance, candle/volume/SMA chart, crossover history, and paper-backtest results. The charts resize through explicit host measurements to avoid a repeated ResizeObserver loop while switching between views.

All backtest output is hypothetical classroom data. It is not investment advice, a forecast, or evidence that the strategy will work later. A historical test cannot account fully for market impact, real execution delays, taxes, data revisions, survivorship/selection effects, or unexpected future events. No broker, wallet, order-routing service, or real-money account is connected.
