# Assignment 4.2 — Indicators, Simulated Trading, and Backtesting

**Project:** Market Pulse  
**Repository:** https://github.com/ManzanKid/part1_travel_app  
**Branch:** `assignment4-part2`  
**Commit:** 3b7050e7f1a75e0b9c9c9bd3d7d951e6dc91f1ca 
**Demo Video:** https://drive.google.com/file/d/1qkHNirBPRQWjmvIuaxaxVvfz-l7GXb5l/view?usp=sharing

## What I Built

For Assignment 4.2, I expanded Market Pulse by adding moving averages, crossover signals, simulated trading, and historical backtesting.

I used Yahoo Finance historical stock data with two simple moving averages, SMA 20 and SMA 50. The chart displays both indicators, along with bullish and bearish crossover signals. I also added a crossover history showing when those signals occurred.

## Simulated Trading and Backtesting

I implemented a simulated account that starts with $10,000. The strategy buys when SMA 20 crosses above SMA 50 and sells when it crosses below.

Signals use completed daily candles, and orders execute at the next trading day's opening price to avoid using future information. The simulation uses whole shares, no margin, and zero commissions or slippage.

The application tracks cash, shares, orders, fills, realized and unrealized profit/loss, and total equity.

## Testing and Results

The automated verification recorded 96 passing backend tests, five frontend unit tests, and four Playwright browser tests. The frontend production build also passed.

I tested historical analysis in my browser using AAPL. The application loaded 251 daily candles from Yahoo Finance and displayed the candlestick chart, volume, both moving averages, and crossover history.

I also ran the backtest. My simulated account finished with **$11,035.30**, representing a **10.35% return** on the $10,000 starting balance. The results showed three completed trades, realized and unrealized profit/loss, and the orders and fills used by the strategy.

I noticed that the equity chart initially displayed normalized values instead of actual dollars. I corrected that issue and verified that the chart's ending value matched the account summary.

## Limitations

The trading results are hypothetical and do not predict future performance. The simulator does not account for trading fees, slippage, taxes, or real-world execution delays.

The automated browser tests used mocked market responses. The GitHub Actions workflow has been created but still needs to be verified after pushing to GitHub.

I used Codex to help implement and test the features and ChatGPT to help plan the work and prepare documentation.

## Supporting Documentation

- [Part 4.2 Design](docs/assignment4/part42-design.md)
- [Part 4.2 Verification](docs/assignment4/part42-verification.md)
- [AI Use Documentation](AI-USE.md)
- [README](README.md)
- [Demonstration Video](https://drive.google.com/file/d/1qkHNirBPRQWjmvIuaxaxVvfz-l7GXb5l/view?usp=sharing)