const dollarFormatter = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

// Backend equity values are integer cents; Lightweight Charts receives dollar units.
export function equityChartPoints(equityCurve) {
  return equityCurve.map((point) => ({
    time: point.date,
    value: Number(point.equity_cents) / 100,
  }))
}

// Chart series values are already dollars, unlike the UI's money(cents) helper.
export function formatEquityDollars(value) {
  return dollarFormatter.format(Number(value))
}
