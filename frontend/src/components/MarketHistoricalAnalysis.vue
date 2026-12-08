<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  createChart,
  createSeriesMarkers,
} from 'lightweight-charts'
import { equityChartPoints, formatEquityDollars } from '../marketEquity.mjs'

const props = defineProps({
  symbol: { type: String, required: true },
})

const API_BASE = '/api/market'
const historical = ref(null)
const candleRows = ref([])
const loadingHistory = ref(false)
const loadingBacktest = ref(false)
const loadError = ref('')
const backtestError = ref('')
const warningMessage = ref('')
const showSma20 = ref(true)
const showSma50 = ref(true)
const startDate = ref('')
const endDate = ref('')
const backtestResult = ref(null)

const priceChartHost = ref(null)
const equityChartHost = ref(null)
let priceChart
let candleSeries
let volumeSeries
let sma20Series
let sma50Series
let signalMarkers
let equityChart
let equitySeries
let historyRequestToken = 0
let backtestRequestToken = 0

const dataSource = computed(() => historical.value?.dataset?.source || historical.value?.source || '')
const isFixture = computed(() => /fixture|mock/i.test(dataSource.value))
const completeDailyCount = computed(() => candleRows.value.filter((candle) => candle.complete).length)
const warmupDailyCount = computed(() => candleRows.value.filter((candle) => (
  candle.complete && (!endDate.value || candle.candle_date <= endDate.value)
)).length)
const signalEvents = computed(() => historical.value?.indicators?.signals || [])
const provisionalEvents = computed(() => historical.value?.indicators?.provisional_signals || [])
const canBacktest = computed(() => Boolean(
  historical.value?.dataset && warmupDailyCount.value >= 50 && startDate.value && endDate.value,
))
const needsMoreHistory = computed(() => Boolean(
  historical.value?.dataset && warmupDailyCount.value < 50,
))

function marketDate(daysAgo = 0) {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(new Date())
  const value = Object.fromEntries(parts.map((part) => [part.type, part.value]))
  const today = new Date(`${value.year}-${value.month}-${value.day}T00:00:00Z`)
  today.setUTCDate(today.getUTCDate() - daysAgo)
  return today.toISOString().slice(0, 10)
}

function setDefaultRange() {
  if (!endDate.value) endDate.value = marketDate(1)
  if (!startDate.value) {
    const first = new Date(`${endDate.value}T00:00:00Z`)
    first.setUTCDate(first.getUTCDate() - 364)
    startDate.value = first.toISOString().slice(0, 10)
  }
}

async function readJson(response) {
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(typeof body.detail === 'string' ? body.detail : `Request failed (${response.status}).`)
  }
  return body
}

function applyHistory(data) {
  backtestRequestToken += 1
  loadingBacktest.value = false
  historical.value = data
  candleRows.value = data?.indicators?.candles || []
  warningMessage.value = data?.warning || ''
  backtestResult.value = null
  equityChart?.remove()
  equityChart = null
  nextTick(() => {
    if (!priceChart && priceChartHost.value) initializePriceChart()
    renderPriceChart()
  })
}

async function loadCachedHistory() {
  const requestToken = ++historyRequestToken
  const requestedSymbol = props.symbol
  loadingHistory.value = true
  loadError.value = ''
  try {
    const response = await fetch(`${API_BASE}/history?symbol=${encodeURIComponent(props.symbol)}`)
    const data = await readJson(response)
    if (requestToken !== historyRequestToken || requestedSymbol !== props.symbol) return
    applyHistory(data)
    if (data.dataset) {
      startDate.value = data.dataset.requested_start_date
      endDate.value = data.dataset.requested_end_date
    } else {
      setDefaultRange()
    }
  } catch (error) {
    if (requestToken !== historyRequestToken || requestedSymbol !== props.symbol) return
    loadError.value = error instanceof Error ? error.message : 'Saved historical data could not be loaded.'
    historical.value = null
    candleRows.value = []
  } finally {
    if (requestToken === historyRequestToken) loadingHistory.value = false
  }
}

async function loadHistoricalData(refresh = false) {
  const requestToken = ++historyRequestToken
  const requestedSymbol = props.symbol
  setDefaultRange()
  loadingHistory.value = true
  loadError.value = ''
  backtestError.value = ''
  try {
    const response = await fetch(`${API_BASE}/history/load`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        symbol: requestedSymbol,
        start_date: startDate.value,
        end_date: endDate.value,
        refresh,
      }),
    })
    const data = await readJson(response)
    if (requestToken !== historyRequestToken || requestedSymbol !== props.symbol) return
    applyHistory(data)
    if (data.stale && data.dataset) {
      startDate.value = data.dataset.requested_start_date
      endDate.value = data.dataset.requested_end_date
    }
  } catch (error) {
    if (requestToken !== historyRequestToken || requestedSymbol !== props.symbol) return
    loadError.value = error instanceof Error
      ? error.message
      : 'Yahoo historical candles are unavailable. Try again later.'
  } finally {
    if (requestToken === historyRequestToken) loadingHistory.value = false
  }
}

function candleTime(candle) {
  return candle.candle_date || candle.time
}

function renderPriceChart() {
  if (!priceChart || !candleSeries) return
  const candles = candleRows.value
  candleSeries.setData(candles.map((candle) => ({
    time: candleTime(candle),
    open: Number(candle.open),
    high: Number(candle.high),
    low: Number(candle.low),
    close: Number(candle.close),
  })))
  volumeSeries.setData(candles.map((candle) => ({
    time: candleTime(candle),
    value: Number(candle.volume || 0),
    color: candle.close >= candle.open ? 'rgba(73, 186, 149, 0.58)' : 'rgba(235, 101, 111, 0.58)',
  })))
  sma20Series.setData(showSma20.value ? candles
    .filter((candle) => candle.sma_short !== null && candle.sma_short !== undefined)
    .map((candle) => ({ time: candleTime(candle), value: Number(candle.sma_short) })) : [])
  sma50Series.setData(showSma50.value ? candles
    .filter((candle) => candle.sma_long !== null && candle.sma_long !== undefined)
    .map((candle) => ({ time: candleTime(candle), value: Number(candle.sma_long) })) : [])
  signalMarkers?.setMarkers(signalEvents.value.map((signal) => ({
    time: signal.time,
    position: signal.type === 'bullish' ? 'belowBar' : 'aboveBar',
    color: signal.type === 'bullish' ? '#48b995' : '#e96a74',
    shape: signal.type === 'bullish' ? 'arrowUp' : 'arrowDown',
    text: signal.type === 'bullish' ? 'Bullish SMA cross' : 'Bearish SMA cross',
  })))
  if (candles.length) priceChart.timeScale().fitContent()
}

function initializePriceChart() {
  if (!priceChartHost.value) return
  priceChart = createChart(priceChartHost.value, {
    width: Math.max(1, priceChartHost.value.clientWidth),
    height: priceChartHost.value.clientHeight || 410,
    layout: { background: { type: 'solid', color: '#101820' }, textColor: '#a9b6c4', fontSize: 12, attributionLogo: true },
    grid: { vertLines: { color: 'rgba(142, 161, 180, 0.10)' }, horzLines: { color: 'rgba(142, 161, 180, 0.10)' } },
    rightPriceScale: { borderColor: 'rgba(142, 161, 180, 0.22)', scaleMargins: { top: 0.08, bottom: 0.27 } },
    timeScale: { borderColor: 'rgba(142, 161, 180, 0.22)', timeVisible: false, rightOffset: 4 },
    localization: { locale: 'en-US' },
  })
  candleSeries = priceChart.addSeries(CandlestickSeries, {
    upColor: '#48b995', downColor: '#e96a74', borderVisible: false,
    wickUpColor: '#48b995', wickDownColor: '#e96a74', priceLineVisible: false,
  })
  volumeSeries = priceChart.addSeries(HistogramSeries, {
    priceScaleId: 'volume', priceFormat: { type: 'volume' }, lastValueVisible: false, priceLineVisible: false,
  })
  priceChart.priceScale('volume').applyOptions({ scaleMargins: { top: 0.80, bottom: 0.02 }, borderVisible: false })
  sma20Series = priceChart.addSeries(LineSeries, { color: '#f4c66a', lineWidth: 2, title: 'SMA 20', lastValueVisible: false, priceLineVisible: false })
  sma50Series = priceChart.addSeries(LineSeries, { color: '#9f8be8', lineWidth: 2, title: 'SMA 50', lastValueVisible: false, priceLineVisible: false })
  signalMarkers = createSeriesMarkers(candleSeries, [])
  renderPriceChart()
}

function money(cents) {
  if (cents === null || cents === undefined) return '—'
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(Number(cents) / 100)
}

function percent(basisPoints) {
  if (basisPoints === null || basisPoints === undefined) return '—'
  return `${(Number(basisPoints) / 100).toFixed(2)}%`
}

async function runBacktest() {
  if (!canBacktest.value) return
  const requestToken = ++backtestRequestToken
  const requestedSymbol = props.symbol
  const requestedDatasetId = historical.value.dataset.dataset_id
  loadingBacktest.value = true
  backtestError.value = ''
  try {
    const response = await fetch(`${API_BASE}/backtest`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        symbol: requestedSymbol,
        dataset_id: requestedDatasetId,
        start_date: startDate.value,
        end_date: endDate.value,
        initial_cash_cents: 1_000_000,
        commission_bps: 0,
        slippage_bps: 0,
      }),
    })
    const result = await readJson(response)
    if (
      requestToken !== backtestRequestToken
      || requestedSymbol !== props.symbol
      || requestedDatasetId !== historical.value?.dataset?.dataset_id
    ) return
    backtestResult.value = result
    await nextTick()
    renderEquityChart()
  } catch (error) {
    if (requestToken !== backtestRequestToken || requestedSymbol !== props.symbol) return
    backtestError.value = error instanceof Error ? error.message : 'The paper backtest could not be completed.'
  } finally {
    if (requestToken === backtestRequestToken) loadingBacktest.value = false
  }
}

function renderEquityChart() {
  if (!equityChartHost.value || !backtestResult.value?.equity_curve?.length) return
  equityChart?.remove()
  equityChart = createChart(equityChartHost.value, {
    width: Math.max(1, equityChartHost.value.clientWidth),
    height: equityChartHost.value.clientHeight || 250,
    layout: { background: { type: 'solid', color: '#101820' }, textColor: '#a9b6c4', fontSize: 12, attributionLogo: true },
    grid: { vertLines: { color: 'rgba(142, 161, 180, 0.08)' }, horzLines: { color: 'rgba(142, 161, 180, 0.08)' } },
    rightPriceScale: { borderColor: 'rgba(142, 161, 180, 0.22)' },
    timeScale: { borderColor: 'rgba(142, 161, 180, 0.22)' },
  })
  equitySeries = equityChart.addSeries(LineSeries, {
    color: '#48b995', lineWidth: 2, title: 'Hypothetical equity',
    priceFormat: { type: 'custom', formatter: formatEquityDollars },
  })
  equitySeries.setData(equityChartPoints(backtestResult.value.equity_curve))
  equityChart.timeScale().fitContent()
}

function resizeCharts() {
  if (priceChart && priceChartHost.value?.isConnected) {
    priceChart.resize(Math.max(1, priceChartHost.value.clientWidth), priceChartHost.value.clientHeight || 410)
  }
  if (equityChart && equityChartHost.value?.isConnected) {
    equityChart.resize(Math.max(1, equityChartHost.value.clientWidth), equityChartHost.value.clientHeight || 250)
  }
}

watch([showSma20, showSma50], renderPriceChart)
watch(() => props.symbol, async () => {
  historyRequestToken += 1
  backtestRequestToken += 1
  loadingHistory.value = false
  loadingBacktest.value = false
  priceChart?.remove()
  priceChart = null
  candleSeries = null
  volumeSeries = null
  sma20Series = null
  sma50Series = null
  signalMarkers = null
  equityChart?.remove()
  equityChart = null
  historical.value = null
  candleRows.value = []
  backtestResult.value = null
  warningMessage.value = ''
  loadError.value = ''
  setDefaultRange()
  await loadCachedHistory()
})

onMounted(async () => {
  setDefaultRange()
  initializePriceChart()
  window.addEventListener('resize', resizeCharts)
  await loadCachedHistory()
})

onBeforeUnmount(() => {
  historyRequestToken += 1
  backtestRequestToken += 1
  window.removeEventListener('resize', resizeCharts)
  signalMarkers = null
  priceChart?.remove()
  equityChart?.remove()
})
</script>

<template>
  <section class="market-history-panel" aria-label="Historical analysis and paper backtest">
    <header class="history-panel-heading">
      <div>
        <p class="history-kicker">Historical analysis · daily candles</p>
        <h2>{{ symbol }} · SMA 20/50</h2>
        <p>Yahoo Finance daily OHLCV is fetched by FastAPI and saved in a versioned local dataset.</p>
      </div>
      <span class="history-paper-label">Hypothetical paper simulation</span>
    </header>

    <section class="history-load-card" aria-label="Load historical Yahoo data">
      <label>
        <span>Start date</span>
        <input v-model="startDate" type="date" :max="endDate || marketDate(1)" />
      </label>
      <label>
        <span>End date</span>
        <input v-model="endDate" type="date" :min="startDate" :max="marketDate(1)" />
      </label>
      <button type="button" :disabled="loadingHistory" @click="loadHistoricalData(false)">
        {{ loadingHistory ? 'Loading Yahoo candles…' : historical?.dataset ? 'Load cached / latest data' : 'Load historical Yahoo data' }}
      </button>
      <button v-if="historical?.dataset" class="history-refresh-button" type="button" :disabled="loadingHistory" @click="loadHistoricalData(true)">
        Refresh from Yahoo
      </button>
    </section>

    <p v-if="loadingHistory" class="history-state" role="status">Loading saved daily candles or requesting Yahoo history…</p>
    <p v-if="loadError" class="history-error" role="alert">{{ loadError }}</p>
    <p v-if="warningMessage" class="history-warning" role="status">{{ warningMessage }}</p>
    <p v-if="isFixture" class="history-fixture-banner" role="note">Automated test fixture — these candles are not real historical market data.</p>

    <div v-if="historical?.dataset" class="history-source-summary">
      <div><span>Source</span><strong>{{ dataSource }}</strong></div>
      <div><span>Timeframe</span><strong>{{ historical.dataset.timeframe }} · New York session date</strong></div>
      <div><span>Saved candles</span><strong>{{ completeDailyCount }}</strong></div>
      <div><span>Data retrieved</span><strong>{{ historical.dataset.fetched_at }}</strong></div>
      <div><span>Data fingerprint</span><strong>{{ historical.dataset.content_sha256.slice(0, 12) }}</strong></div>
    </div>

    <p v-if="!loadingHistory && !loadError && !historical?.dataset" class="history-empty" role="status">
      <strong>No saved daily candles for {{ symbol }} yet.</strong>
      Select a completed date range and load historical Yahoo data. No sample prices are inserted.
    </p>

    <template v-if="historical?.dataset">
      <div class="history-indicator-controls" role="group" aria-label="Chart indicators">
        <span>Indicators</span>
        <label><input v-model="showSma20" type="checkbox" /> SMA 20</label>
        <label><input v-model="showSma50" type="checkbox" /> SMA 50</label>
        <span class="indicator-legend sma20-legend">20 sessions</span>
        <span class="indicator-legend sma50-legend">50 sessions</span>
      </div>

      <section class="history-chart-card" aria-label="Daily candles, volume, and moving averages">
        <div class="history-chart-caption">
          <div><h3>Daily OHLCV</h3><p>SMAs use completed daily Close values only.</p></div>
          <div class="history-chart-legend"><span>Price</span><span>SMA 20</span><span>SMA 50</span><span>Volume</span></div>
        </div>
        <div ref="priceChartHost" class="history-price-chart" role="img" :aria-label="`${symbol} daily candles with SMA 20, SMA 50, and volume`"></div>
        <div v-if="!candleRows.length" class="history-empty-chart">No daily candles are available in this cached dataset.</div>
      </section>

      <section class="history-signals-card" aria-label="Crossover signal history">
        <div class="history-section-heading"><div><h3>Crossover history</h3><p>Bullish: SMA 20 crosses above SMA 50. Bearish: SMA 20 crosses below SMA 50.</p></div></div>
        <p v-if="!signalEvents.length" class="history-muted">No finalized crossovers in this date range. SMA values appear only after their full warm-up windows.</p>
        <ol v-else class="signal-history-list">
          <li v-for="(signal, index) in signalEvents.slice().reverse()" :key="`${signal.time}-${signal.type}-${index}`" :class="`signal-${signal.type}`">
            <strong>{{ signal.type === 'bullish' ? 'Bullish crossover' : 'Bearish crossover' }}</strong>
            <time>{{ signal.time }}</time>
            <span>SMA 20 {{ signal.short_sma.toFixed(2) }} · SMA 50 {{ signal.long_sma.toFixed(2) }}</span>
          </li>
        </ol>
        <p v-if="provisionalEvents.length" class="history-warning">A current incomplete candle has a provisional crossover only; it is excluded from finalized history and paper trades.</p>
      </section>

      <section class="paper-backtest-card" aria-label="SMA crossover paper backtest">
        <div class="history-section-heading">
          <div><p class="history-kicker">Paper backtest</p><h3>Run the SMA crossover strategy</h3><p>Signals use the close; fills use the next selected daily candle open.</p></div>
          <button type="button" :disabled="!canBacktest || loadingBacktest" @click="runBacktest">
            {{ loadingBacktest ? 'Running…' : 'Run backtest' }}
          </button>
        </div>
        <p v-if="needsMoreHistory" class="history-warning" role="status">At least 50 completed daily candles are required before SMA 50 can be calculated.</p>
        <p v-if="backtestError" class="history-error" role="alert">{{ backtestError }}</p>
        <p class="paper-assumptions">Starting cash {{ money(1_000_000) }} · long only · whole shares · no margin · 0 commission · 0 slippage</p>

        <template v-if="backtestResult">
          <p class="history-fixture-banner" role="note">Hypothetical result from saved {{ backtestResult.timeframe }} Yahoo candles. Past simulation results do not predict future results.</p>
          <div class="paper-summary-grid" aria-label="Paper account results">
            <article><span>Ending equity</span><strong>{{ money(backtestResult.summary.total_equity_cents) }}</strong></article>
            <article><span>Cash balance</span><strong>{{ money(backtestResult.summary.cash_balance_cents) }}</strong></article>
            <article><span>Shares held</span><strong>{{ backtestResult.summary.shares_held }}</strong></article>
            <article><span>Realized P&amp;L</span><strong>{{ money(backtestResult.summary.realized_pnl_cents) }}</strong></article>
            <article><span>Unrealized P&amp;L</span><strong>{{ money(backtestResult.summary.unrealized_pnl_cents) }}</strong></article>
            <article><span>Return / max drawdown</span><strong>{{ percent(backtestResult.summary.strategy_return_bps) }} / {{ percent(backtestResult.summary.max_drawdown_bps) }}</strong></article>
            <article><span>Closed trades</span><strong>{{ backtestResult.summary.trade_count }}</strong></article>
            <article><span>Position cost basis</span><strong>{{ money(backtestResult.summary.position_cost_basis_cents) }}</strong></article>
          </div>
          <div class="equity-curve-card">
            <h4>Hypothetical account equity by session</h4>
            <div ref="equityChartHost" class="equity-chart-host" role="img" aria-label="Hypothetical paper account equity curve"></div>
          </div>

          <div class="backtest-tables-grid">
            <section><h4>Completed trades</h4>
              <p v-if="!backtestResult.trades.length" class="history-muted">No completed long trades in this range.</p>
              <div v-else class="history-table-scroll"><table><thead><tr><th>Entry</th><th>Exit</th><th>Shares</th><th>Entry price</th><th>Exit price</th><th>Realized P&amp;L</th></tr></thead><tbody>
                <tr v-for="trade in backtestResult.trades" :key="trade.trade_id"><td>{{ trade.entry_date }}</td><td>{{ trade.exit_date }}</td><td>{{ trade.quantity }}</td><td>{{ money(trade.entry_price_cents) }}</td><td>{{ money(trade.exit_price_cents) }}</td><td>{{ money(trade.realized_pnl_cents) }}</td></tr>
              </tbody></table></div>
            </section>
            <section><h4>Orders and fills</h4>
              <p v-if="!backtestResult.orders.length" class="history-muted">No crossover orders were generated.</p>
              <div v-else class="history-table-scroll"><table><thead><tr><th>Signal date</th><th>Side</th><th>Status</th><th>Fill date</th><th>Shares</th><th>Fill price</th></tr></thead><tbody>
                <tr v-for="order in backtestResult.orders" :key="order.order_id"><td>{{ order.signal_date }}</td><td>{{ order.side.toUpperCase() }}</td><td>{{ order.status }}<small v-if="order.message">{{ order.message }}</small></td><td>{{ order.fill_date || '—' }}</td><td>{{ order.quantity || '—' }}</td><td>{{ money(order.fill_price_cents) }}</td></tr>
              </tbody></table></div>
            </section>
          </div>
        </template>
      </section>
    </template>

    <aside class="history-methodology-note">
      <strong>Data and simulation notes</strong>
      <p>Yahoo's daily Open/High/Low/Close are stored with Adj Close, Dividends, and Stock Splits. SMA and simulated fills use Yahoo's OHLC Close/Open values with <code>auto_adjust=false</code>; dividends are not reinvested. Yahoo may split-adjust historical OHLC, and its data can be revised, delayed, incomplete, or unavailable. The backtest is hypothetical and cannot predict future performance.</p>
    </aside>
  </section>
</template>

<style scoped>
.market-history-panel { display: grid; gap: 18px; color: #e8eef3; }
.history-panel-heading, .history-section-heading, .history-chart-caption { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; }
.history-panel-heading { padding: 8px 2px 2px; }
.history-panel-heading h2, .history-section-heading h3, .history-chart-caption h3 { margin: 0; color: #f4f7f9; }
.history-panel-heading h2 { font-size: clamp(1.4rem, 3vw, 1.9rem); }
.history-panel-heading p, .history-chart-caption p, .history-section-heading p { margin: 6px 0 0; color: #9eacb9; line-height: 1.5; }
.history-kicker { margin: 0 0 6px !important; color: #78d5b5 !important; font-size: .72rem; font-weight: 800; letter-spacing: .12em; text-transform: uppercase; }
.history-paper-label { flex: 0 0 auto; padding: 9px 12px; border: 1px solid rgba(72,185,149,.35); border-radius: 999px; color: #9de4c9; font-size: .78rem; font-weight: 700; }
.history-load-card, .history-chart-card, .history-signals-card, .paper-backtest-card, .history-methodology-note { padding: 18px; border: 1px solid rgba(142,161,180,.18); border-radius: 16px; background: #141e27; box-shadow: 0 12px 32px rgba(0,0,0,.16); }
.history-load-card { display: flex; align-items: end; flex-wrap: wrap; gap: 12px; }
.history-load-card label { display: grid; gap: 6px; min-width: 155px; color: #aab6c2; font-size: .78rem; font-weight: 650; }
.history-load-card input { min-height: 42px; padding: 8px 10px; border: 1px solid #344554; border-radius: 10px; background: #0e171e; color: #f1f5f8; color-scheme: dark; }
.history-load-card button, .history-section-heading button { min-height: 42px; padding: 0 15px; border: 1px solid transparent; border-radius: 10px; background: #48b995; color: #0c211b; font: inherit; font-weight: 800; cursor: pointer; }
.history-load-card .history-refresh-button { border-color: #3c5261; background: #202d38; color: #e6edf2; }
.history-load-card button:disabled, .history-section-heading button:disabled { opacity: .54; cursor: not-allowed; }
.history-source-summary { display: grid; grid-template-columns: repeat(5, minmax(0,1fr)); gap: 10px; }
.history-source-summary > div, .paper-summary-grid article { min-width: 0; padding: 12px; border: 1px solid rgba(142,161,180,.14); border-radius: 12px; background: #121b23; }
.history-source-summary span, .paper-summary-grid span { display: block; margin-bottom: 5px; color: #93a3b1; font-size: .72rem; }
.history-source-summary strong { display: block; overflow-wrap: anywhere; color: #e7edf2; font-size: .8rem; }
.history-state, .history-empty, .history-error, .history-warning, .history-fixture-banner { margin: 0; padding: 12px 14px; border-radius: 10px; line-height: 1.5; }
.history-state, .history-empty { background: #17242d; color: #c4d0d9; }
.history-empty strong { display: block; margin-bottom: 4px; color: #eff4f7; }
.history-error { border: 1px solid rgba(233,106,116,.35); background: rgba(120,38,48,.18); color: #ffc0c4; }
.history-warning { border: 1px solid rgba(244,198,106,.28); background: rgba(120,88,31,.18); color: #f5d58f; }
.history-fixture-banner { border: 1px solid rgba(244,198,106,.35); background: rgba(112,80,24,.23); color: #f5d58f; font-weight: 750; }
.history-indicator-controls { display: flex; align-items: center; flex-wrap: wrap; gap: 14px; padding: 12px 15px; border: 1px solid rgba(142,161,180,.17); border-radius: 12px; background: #121b23; color: #d8e1e8; }
.history-indicator-controls > span:first-child { color: #94a4b1; font-size: .78rem; font-weight: 750; text-transform: uppercase; letter-spacing: .08em; }
.history-indicator-controls label { display: flex; align-items: center; gap: 7px; font-size: .82rem; font-weight: 700; }
.history-indicator-controls input { accent-color: #48b995; }
.indicator-legend { font-size: .77rem; }
.sma20-legend { color: #f4c66a; }
.sma50-legend { color: #b5a5f1; }
.history-chart-caption { align-items: center; margin-bottom: 14px; }
.history-chart-legend { display: flex; flex-wrap: wrap; gap: 12px; color: #aab6c2; font-size: .74rem; }
.history-chart-legend span:nth-child(2) { color: #f4c66a; }
.history-chart-legend span:nth-child(3) { color: #b5a5f1; }
.history-chart-host, .history-price-chart { height: 410px; min-height: 410px; width: 100%; }
.history-empty-chart { padding: 20px; color: #9eacb9; text-align: center; }
.history-signals-card h3, .paper-backtest-card h3 { font-size: 1.08rem; }
.history-muted { margin: 12px 0 0; color: #97a5b1; font-size: .86rem; line-height: 1.5; }
.signal-history-list { display: grid; gap: 8px; max-height: 230px; overflow: auto; margin: 14px 0 0; padding: 0; list-style: none; }
.signal-history-list li { display: grid; grid-template-columns: minmax(150px,1fr) auto minmax(190px,1.2fr); gap: 12px; align-items: center; padding: 10px 12px; border: 1px solid rgba(142,161,180,.13); border-radius: 10px; background: #111a22; font-size: .82rem; }
.signal-history-list time, .signal-history-list span { color: #a1afba; }
.signal-bullish strong { color: #8cdec0; }
.signal-bearish strong { color: #f39ca4; }
.paper-backtest-card { display: grid; gap: 16px; }
.paper-assumptions { margin: 0; color: #aab6c2; font-size: .78rem; }
.paper-summary-grid { display: grid; grid-template-columns: repeat(4, minmax(0,1fr)); gap: 10px; }
.paper-summary-grid strong { color: #f1f5f8; font-size: 1.02rem; font-variant-numeric: tabular-nums; }
.equity-curve-card { padding: 14px; border: 1px solid rgba(142,161,180,.14); border-radius: 12px; background: #111a22; }
.equity-curve-card h4, .backtest-tables-grid h4 { margin: 0 0 12px; color: #e7edf2; font-size: .9rem; }
.equity-chart-host { height: 250px; min-height: 250px; width: 100%; }
.backtest-tables-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.backtest-tables-grid section { min-width: 0; padding: 14px; border: 1px solid rgba(142,161,180,.14); border-radius: 12px; background: #111a22; }
.history-table-scroll { overflow-x: auto; }
.history-table-scroll table { width: 100%; border-collapse: collapse; color: #dfe6eb; font-size: .76rem; white-space: nowrap; }
.history-table-scroll th { padding: 8px 7px; color: #9eacb9; font-weight: 700; text-align: left; }
.history-table-scroll td { padding: 9px 7px; border-top: 1px solid rgba(142,161,180,.12); font-variant-numeric: tabular-nums; }
.history-table-scroll td small { display: block; max-width: 220px; color: #e5c57e; white-space: normal; }
.history-methodology-note { color: #aab6c2; font-size: .8rem; line-height: 1.6; }
.history-methodology-note strong { color: #eaf0f4; }
.history-methodology-note p { margin: 6px 0 0; }
.history-methodology-note code { color: #c2b6ef; }
button:focus-visible, input:focus-visible { outline: 3px solid #9f8be8; outline-offset: 2px; }

@media (max-width: 900px) {
  .history-source-summary { grid-template-columns: repeat(3, minmax(0,1fr)); }
  .paper-summary-grid { grid-template-columns: repeat(2, minmax(0,1fr)); }
  .backtest-tables-grid { grid-template-columns: 1fr; }
}
@media (max-width: 620px) {
  .history-panel-heading, .history-chart-caption, .history-section-heading { align-items: stretch; flex-direction: column; }
  .history-paper-label { align-self: flex-start; }
  .history-load-card > * { width: 100%; }
  .history-load-card label { min-width: 0; }
  .history-source-summary { grid-template-columns: repeat(2, minmax(0,1fr)); }
  .signal-history-list li { grid-template-columns: 1fr; gap: 4px; }
  .history-chart-host, .history-price-chart { height: 330px; min-height: 330px; }
  .history-chart-card, .history-signals-card, .paper-backtest-card { padding: 13px; }
}
</style>
