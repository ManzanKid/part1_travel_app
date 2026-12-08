import { expect, test } from '@playwright/test'

function completedWeekdays(start, end) {
  const values = []
  const day = new Date(`${start}T12:00:00Z`)
  const last = new Date(`${end}T12:00:00Z`)
  while (day <= last) {
    if (day.getUTCDay() !== 0 && day.getUTCDay() !== 6) values.push(day.toISOString().slice(0, 10))
    day.setUTCDate(day.getUTCDate() + 1)
  }
  return values
}

function makeHistoryFixture() {
  const endDate = new Date()
  endDate.setUTCDate(endDate.getUTCDate() - 1)
  while (endDate.getUTCDay() === 0 || endDate.getUTCDay() === 6) endDate.setUTCDate(endDate.getUTCDate() - 1)
  const startDate = new Date(endDate)
  startDate.setUTCDate(startDate.getUTCDate() - 364)
  const start = startDate.toISOString().slice(0, 10)
  const end = endDate.toISOString().slice(0, 10)
  const dates = completedWeekdays(start, end)
  const candles = dates.map((candleDate, index) => {
    const close = 100 + index * 0.25
    return {
      candle_date: candleDate,
      time: candleDate,
      open: close - 0.3,
      high: close + 1,
      low: close - 1,
      close,
      adjusted_close: close,
      volume: 1_000_000 + index,
      complete: true,
      sma_short: index < 20 ? null : close - (index < 55 ? 1.5 : 0.25),
      sma_long: index < 50 ? null : close - 0.75,
    }
  })
  const signals = dates.length > 55 ? [{
    time: dates[55], type: 'bullish', short_sma: candles[55].sma_short,
    long_sma: candles[55].sma_long, finalized: true,
  }] : []
  return {
    symbol: 'AAPL',
    source: 'Playwright fixture (not Yahoo market data)',
    timeframe: '1d',
    cache_hit: true,
    stale: false,
    warning: null,
    dataset: {
      dataset_id: 'a'.repeat(64),
      symbol: 'AAPL',
      source: 'Playwright fixture (not Yahoo market data)',
      timeframe: '1d',
      source_timezone: 'America/New_York',
      requested_start_date: start,
      requested_end_date: end,
      data_start_date: dates[0],
      data_end_date: dates.at(-1),
      fetched_at: '2026-12-01T12:00:00Z',
      content_sha256: 'b'.repeat(64),
    },
    candles,
    indicators: {
      candles,
      signals,
      provisional_signals: [],
      short_window: 20,
      long_window: 50,
    },
  }
}

function makeBacktestFixture(history) {
  const first = history.candles[60].candle_date
  const second = history.candles[61].candle_date
  const last = history.candles.at(-1).candle_date
  return {
    backtest_id: 'c'.repeat(64),
    symbol: 'AAPL',
    dataset_id: history.dataset.dataset_id,
    timeframe: '1d',
    hypothetical: true,
    orders: [{
      order_id: '0001-buy-2026-01-01', side: 'buy', status: 'filled',
      signal_date: first, fill_date: second, quantity: 80,
      fill_price_cents: 12_500, message: null,
    }],
    trades: [{
      trade_id: 'T0001', entry_date: second, exit_date: last,
      quantity: 80, entry_price_cents: 12_500, exit_price_cents: 13_500,
      realized_pnl_cents: 80_000,
    }],
    equity_curve: [
      { date: second, equity_cents: 1_000_000 },
      { date: last, equity_cents: 1_080_000 },
    ],
    summary: {
      initial_cash_cents: 1_000_000,
      cash_balance_cents: 1_080_000,
      shares_held: 0,
      position_cost_basis_cents: 0,
      position_market_value_cents: 0,
      total_equity_cents: 1_080_000,
      realized_pnl_cents: 80_000,
      unrealized_pnl_cents: 0,
      strategy_return_bps: 800,
      max_drawdown_bps: 125,
      trade_count: 1,
    },
  }
}

async function installApiMocks(page, { historyAvailable = true, historyFails = false, historyStale = false } = {}) {
  const history = makeHistoryFixture()
  const backtest = makeBacktestFixture(history)

  await page.route('**/api/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    let body = {}
    let status = 200
    if (url.pathname.endsWith('/api/market/candles')) {
      body = { symbol: 'AAPL', source: 'Yahoo Finance via yfinance AsyncWebSocket', count: 0, candles: [] }
    } else if (url.pathname.endsWith('/api/market/status')) {
      body = { symbol: 'AAPL', status: 'disconnected', source: 'Yahoo Finance via yfinance AsyncWebSocket', latest: null, source_age_seconds: null }
    } else if (url.pathname.endsWith('/api/market/summary')) {
      body = { observation_count: 0, duplicate_receipts: 0, out_of_order_count: 0, late_count: 0, candle_count: 0 }
    } else if (url.pathname.endsWith('/api/market/indicators')) {
      body = { symbol: 'AAPL', timeframe: '1m', candles: [], signals: [], provisional_signals: [] }
    } else if (url.pathname.endsWith('/api/market/history/load')) {
      if (historyFails) {
        status = 503
        body = { detail: 'Yahoo historical data is unavailable and no saved candles cover this range. Try again later.' }
      } else {
        body = historyStale
          ? { ...history, stale: true, warning: 'Yahoo could not refresh this range; showing previously saved Yahoo candles.' }
          : history
      }
    } else if (url.pathname.endsWith('/api/market/history')) {
      body = historyAvailable ? history : {
        symbol: 'AAPL', source: 'Yahoo Finance historical daily data', timeframe: '1d',
        dataset: null, candles: [], indicators: { candles: [], signals: [], provisional_signals: [] },
      }
    } else if (url.pathname.endsWith('/api/market/backtest')) {
      body = backtest
    } else if (url.pathname.endsWith('/api/pausepath/preferences')) {
      body = { simpler_view: false }
    } else if (url.pathname.endsWith('/api/pausepath/history')) {
      body = { sessions: [], conversations: [], last_skill_id: null }
    }
    await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) })
  })

  await page.routeWebSocket('**/ws/market*', (socket) => {
    socket.onMessage(() => {})
  })
}

async function openMarketDashboard(page, options) {
  await installApiMocks(page, options)
  await page.goto('/')
  await page.getByRole('button', { name: 'Market Workstation' }).click()
  await page.getByRole('button', { name: 'Historical analysis' }).waitFor()
}

test('historical view loads fixture data, toggles SMA lines, and displays the paper backtest', async ({ page }) => {
  await openMarketDashboard(page, { historyAvailable: false })
  await page.getByRole('button', { name: 'Historical analysis' }).click()
  await expect(page.getByText('No saved daily candles for AAPL yet.')).toBeVisible()

  await page.getByRole('button', { name: 'Load historical Yahoo data' }).click()
  await expect(page.getByText('Automated test fixture — these candles are not real historical market data.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Daily OHLCV' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Crossover history' })).toBeVisible()
  await expect(page.getByRole('checkbox', { name: 'SMA 20' })).toBeChecked()
  await page.getByRole('checkbox', { name: 'SMA 20' }).uncheck()
  await expect(page.getByRole('checkbox', { name: 'SMA 20' })).not.toBeChecked()
  await page.getByRole('checkbox', { name: 'SMA 20' }).check()

  await page.getByRole('button', { name: 'Run backtest' }).click()
  await expect(page.getByText('Hypothetical account equity by session')).toBeVisible()
  await expect(page.getByRole('article').filter({ hasText: 'Ending equity' }).getByText('$10,800.00')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Completed trades' })).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Orders and fills' })).toBeVisible()
  await expect(page.getByText('Automated test fixture — these candles are not real historical market data.')).toBeVisible()

  await page.getByRole('button', { name: 'Replay', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Recorded market replay' })).toBeVisible()
  await page.getByRole('button', { name: 'Live feed' }).click()
  await expect(page.getByRole('region', { name: 'Current market quote' })).toBeVisible()
})

test('an empty history and Yahoo error remain clear and actionable', async ({ page }) => {
  await openMarketDashboard(page, { historyAvailable: false, historyFails: true })
  await page.getByRole('button', { name: 'Historical analysis' }).click()
  await expect(page.getByText('No saved daily candles for AAPL yet.')).toBeVisible()
  await page.getByRole('button', { name: 'Load historical Yahoo data' }).click()
  await expect(page.getByRole('alert')).toContainText('Yahoo historical data is unavailable')
})

test('a provider outage labels overlapping saved Yahoo candles as stale', async ({ page }) => {
  await openMarketDashboard(page, { historyAvailable: false, historyStale: true })
  await page.getByRole('button', { name: 'Historical analysis' }).click()
  await page.getByRole('button', { name: 'Load historical Yahoo data' }).click()
  await expect(page.getByText('Yahoo could not refresh this range; showing previously saved Yahoo candles.')).toBeVisible()
  await expect(page.getByText('Automated test fixture — these candles are not real historical market data.')).toBeVisible()
})

test('historical controls and chart fit a narrow browser viewport', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openMarketDashboard(page, { historyAvailable: false })
  await page.getByRole('button', { name: 'Historical analysis' }).click()
  await page.getByRole('button', { name: 'Load historical Yahoo data' }).click()
  await expect(page.getByRole('heading', { name: 'Daily OHLCV' })).toBeVisible()
  const dimensions = await page.evaluate(() => ({
    viewport: window.innerWidth,
    document: document.documentElement.scrollWidth,
  }))
  expect(dimensions.document).toBeLessThanOrEqual(dimensions.viewport)
})
