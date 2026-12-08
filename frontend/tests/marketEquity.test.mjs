import assert from 'node:assert/strict'
import test from 'node:test'
import { equityChartPoints, formatEquityDollars } from '../src/marketEquity.mjs'

test('equity chart uses dollar values that match the backend account summary', () => {
  const backendResult = {
    summary: { initial_cash_cents: 1_000_000, total_equity_cents: 1_103_530 },
    equity_curve: [
      { date: '2026-01-05', equity_cents: 1_000_000 },
      { date: '2026-02-05', equity_cents: 1_103_530 },
    ],
  }

  const chartPoints = equityChartPoints(backendResult.equity_curve)
  assert.equal(chartPoints[0].value, 10_000)
  assert.equal(chartPoints.at(-1).value, backendResult.summary.total_equity_cents / 100)
  assert.equal(chartPoints.at(-1).value, 11_035.3)
  assert.equal(formatEquityDollars(chartPoints[0].value), '$10,000.00')
  assert.equal(formatEquityDollars(chartPoints.at(-1).value), '$11,035.30')
})
