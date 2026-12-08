# Assignment 4.1 — Market Data and Dashboard

**Project:** Market Pulse  
**Repository:** https://github.com/ManzanKid/part1_travel_app  
**Branch:** `assignment4-part1`  
**Commit:** b74085e076b39b7cf6b053b3c30e98fead530244 
**Demo:** https://drive.google.com/file/d/1rZMoDRXQnClXerpnTyPVe3N7_thadIIy/view?usp=sharing

## What I Built

For Assignment 4.1, I created Market Pulse, a stock market dashboard using Vue, FastAPI, SQLite, and Yahoo Finance.

The dashboard uses WebSockets to receive market updates and is designed to display one-minute candlestick charts with volume. I also added stock selection, connection status, data timestamps, and a display showing how old the market information is.

I used TradingView's Lightweight Charts library for the charts. I wanted the interface to look like a trading workstation without making it too complicated.

## Database and Replay

I added SQLite storage for market observations and candles. The backend keeps track of timestamps, candle completion, revisions, and duplicate observations.

I also implemented Replay mode so previously recorded observations can be played back without requiring a live Yahoo connection.

The automated tests checked how the backend handles duplicate, revised, and out-of-order observations. This is important because market updates do not always arrive in perfect order.

## Testing and My Observations

Codex ran 78 backend tests and five frontend tests, which passed. The production build also completed successfully.

I opened Market Pulse in my browser and tested the dashboard. The interface loaded correctly, and I could switch between stock symbols and Live feed and Replay.

One thing I noticed was that Yahoo Finance showed a Stale connection status because no recent quote had arrived. The chart stayed empty instead of displaying made-up prices.

When I checked the database through the API, it returned zero saved AAPL observations. Replay also correctly showed that no saved observations were available.

A short Yahoo connection test succeeded, but no genuine quote arrived during that check. The storage and replay logic passed mocked tests, although I haven't verified the complete live-data path with a real quote yet.

My verification details are in [part41-verification.md](docs/assignment4/part41-verification.md).

## Limitations and Next Steps

The biggest limitation is that I haven't captured a real Yahoo Finance quote updating the chart and SQLite database. That still needs verification during active market hours.

For Assignment 4.2, I'll build on this dashboard by adding moving averages, simulated trading, and backtesting.

I used Codex to help implement and test the application and ChatGPT for planning and documentation. Additional details are recorded in [AI-USE.md](AI-USE.md).

## Supporting Files

- [Design and database notes](docs/assignment4/part41-design.md)
- [Verification results](docs/assignment4/part41-verification.md)
- [README and setup instructions](README.md)
- [Demonstration video](https://drive.google.com/file/d/1rZMoDRXQnClXerpnTyPVe3N7_thadIIy/view?usp=sharing)