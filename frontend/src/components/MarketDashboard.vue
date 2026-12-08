<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { CandlestickSeries, HistogramSeries, LineSeries, createChart, createSeriesMarkers } from 'lightweight-charts'
import MarketHistoricalAnalysis from './MarketHistoricalAnalysis.vue'

// TradingView Lightweight Charts™ Copyright (с) 2025 TradingView, Inc. https://www.tradingview.com/

const API_BASE = '/api/market'
const symbols = ref(['AAPL', 'MSFT'])
const selectedSymbol = ref('AAPL')
const mode = ref('live')
const status = ref('connecting')
const connectionMessage = ref('Starting the Yahoo Finance connection…')
const source = ref('Yahoo Finance via yfinance AsyncWebSocket')
const latest = ref(null)
const sourceAge = ref(null)
const chartCandles = ref([])
const loading = ref(false)
const errorMessage = ref('')
const replayEvents = ref([])
const replayIndex = ref(-1)
const replayMessage = ref('')
const replayPlaying = ref(false)
const auditSummary = ref(null)
const indicatorRows = ref([])
const indicatorSignals = ref([])
const showSma20 = ref(true)
const showSma50 = ref(true)

const chartHost = ref(null)
let chart
let candleSeries
let volumeSeries
let sma20Series
let sma50Series
let signalMarkers
let socket
let socketRetryTimer
let socketRetryDelay = 1000
let ageTimer
let replayTimer

const statusLabel = computed(() => mode.value === 'replay'
  ? 'Replay'
  : status.value.charAt(0).toUpperCase() + status.value.slice(1))

const statusClass = computed(() => mode.value === 'replay' ? 'replay' : status.value)

const ageLabel = computed(() => {
  if (mode.value === 'replay' && latest.value?.source_timestamp && latest.value?.received_at) {
    const delay = Math.max(0, Math.floor(
      Date.parse(latest.value.received_at) - latest.value.source_timestamp * 1000,
    ) / 1000)
    return `${formatAge(delay)} when recorded`
  }
  if (sourceAge.value === null) return 'Waiting for first quote'
  return formatAge(sourceAge.value)
})

const latestPrice = computed(() => {
  if (!latest.value || !Number.isFinite(Number(latest.value.price))) return '—'
  const currency = latest.value.currency || 'USD'
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 4,
    }).format(Number(latest.value.price))
  } catch {
    return `${Number(latest.value.price).toFixed(2)} ${currency}`
  }
})

const displayedTimestamp = computed(() => {
  if (!latest.value?.source_timestamp) return 'No source timestamp yet'
  return new Date(latest.value.source_timestamp * 1000).toLocaleString('en-US', {
    timeZone: 'UTC',
    dateStyle: 'medium',
    timeStyle: 'medium',
    timeZoneName: 'short',
  })
})

const displayedReceipt = computed(() => latest.value?.received_at
  ? new Date(latest.value.received_at).toLocaleString('en-US', {
    timeZone: 'UTC',
    dateStyle: 'medium',
    timeStyle: 'medium',
    timeZoneName: 'short',
  })
  : 'No message received yet')

const currentCandle = computed(() => chartCandles.value.at(-1) || null)

function formatAge(seconds) {
  const safeSeconds = Math.max(0, Math.floor(seconds))
  if (safeSeconds < 60) return `${safeSeconds}s`
  if (safeSeconds < 3600) return `${Math.floor(safeSeconds / 60)}m ${safeSeconds % 60}s`
  return `${Math.floor(safeSeconds / 3600)}h ${Math.floor((safeSeconds % 3600) / 60)}m`
}

function setSourceAge() {
  if (!latest.value?.source_timestamp) {
    sourceAge.value = null
    return
  }
  sourceAge.value = Math.max(0, Math.floor(Date.now() / 1000 - latest.value.source_timestamp))
  if (mode.value === 'live' && socket?.readyState === WebSocket.OPEN) {
    if (sourceAge.value > 90 && status.value === 'connected') status.value = 'stale'
    if (sourceAge.value <= 90 && status.value === 'stale') status.value = 'connected'
  }
}

function candleData(candle) {
  return {
    time: Number(candle.time),
    open: Number(candle.open),
    high: Number(candle.high),
    low: Number(candle.low),
    close: Number(candle.close),
  }
}

function volumeData(candle) {
  if (candle.volume === null || candle.volume === undefined) return { time: Number(candle.time) }
  return {
    time: Number(candle.time),
    value: Number(candle.volume),
    color: candle.close >= candle.open ? 'rgba(73, 186, 149, 0.62)' : 'rgba(235, 101, 111, 0.62)',
  }
}

function setChartData(candles) {
  const ordered = [...candles].sort((left, right) => Number(left.time) - Number(right.time))
  chartCandles.value = ordered.slice(-1000)
  if (!candleSeries || !volumeSeries) return
  candleSeries.setData(chartCandles.value.map(candleData))
  volumeSeries.setData(chartCandles.value.map(volumeData))
  renderLiveIndicators()
  if (chartCandles.value.length) chart.timeScale().fitContent()
}

function renderLiveIndicators() {
  if (!sma20Series || !sma50Series) return
  sma20Series.setData(showSma20.value ? indicatorRows.value
    .filter((row) => row.sma_short !== null && row.sma_short !== undefined)
    .map((row) => ({ time: Number(row.time), value: Number(row.sma_short) })) : [])
  sma50Series.setData(showSma50.value ? indicatorRows.value
    .filter((row) => row.sma_long !== null && row.sma_long !== undefined)
    .map((row) => ({ time: Number(row.time), value: Number(row.sma_long) })) : [])
  signalMarkers?.setMarkers(indicatorSignals.value.map((signal) => ({
    time: Number(signal.time),
    position: signal.type === 'bullish' ? 'belowBar' : 'aboveBar',
    color: signal.type === 'bullish' ? '#48b995' : '#e96a74',
    shape: signal.type === 'bullish' ? 'arrowUp' : 'arrowDown',
    text: signal.type === 'bullish' ? 'Bullish SMA cross' : 'Bearish SMA cross',
  })))
}

function setLiveIndicatorData(data) {
  indicatorRows.value = data.candles || []
  indicatorSignals.value = data.signals || []
  renderLiveIndicators()
}

function updateLiveIndicator(row) {
  if (!row) return
  const key = Number(row.time)
  const index = indicatorRows.value.findIndex((item) => Number(item.time) === key)
  if (index >= 0) {
    const rows = [...indicatorRows.value]
    rows[index] = row
    indicatorRows.value = rows
  } else {
    indicatorRows.value = [...indicatorRows.value, row]
      .sort((left, right) => Number(left.time) - Number(right.time))
      .slice(-500)
  }
  if (row.signal && !indicatorSignals.value.some((signal) => Number(signal.time) === key && signal.type === row.signal)) {
    indicatorSignals.value = [...indicatorSignals.value, {
      time: key,
      type: row.signal,
      short_sma: row.sma_short,
      long_sma: row.sma_long,
      finalized: true,
    }].slice(-100)
  }
  renderLiveIndicators()
}

function updateLiveCandle(candle) {
  if (!candle || !candleSeries || !volumeSeries) return
  const existing = chartCandles.value.findIndex((item) => Number(item.time) === Number(candle.time))
  const lastTime = chartCandles.value.at(-1)?.time
  if (existing >= 0 && existing !== chartCandles.value.length - 1) return
  if (lastTime !== undefined && Number(candle.time) < Number(lastTime)) return
  if (existing < 0) chartCandles.value = [...chartCandles.value, candle].slice(-1000)
  else chartCandles.value[existing] = candle
  candleSeries.update(candleData(candle))
  volumeSeries.update(volumeData(candle))
}

async function readJson(response) {
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    throw new Error(typeof body.detail === 'string' ? body.detail : `Request failed (${response.status}).`)
  }
  return body
}

async function loadDashboard() {
  loading.value = true
  errorMessage.value = ''
  try {
    const [candleResponse, statusResponse, summaryResponse, indicatorResponse] = await Promise.all([
      fetch(`${API_BASE}/candles?symbol=${encodeURIComponent(selectedSymbol.value)}&limit=500`),
      fetch(`${API_BASE}/status?symbol=${encodeURIComponent(selectedSymbol.value)}`),
      fetch(`${API_BASE}/summary?symbol=${encodeURIComponent(selectedSymbol.value)}`),
      fetch(`${API_BASE}/indicators?symbol=${encodeURIComponent(selectedSymbol.value)}&timeframe=1m&limit=500`),
    ])
    const [candleDataResult, statusData, summary, indicators] = await Promise.all([
      readJson(candleResponse), readJson(statusResponse), readJson(summaryResponse), readJson(indicatorResponse),
    ])
    source.value = candleDataResult.source
    setChartData(candleDataResult.candles || [])
    status.value = statusData.status || 'disconnected'
    connectionMessage.value = statusData.error || statusDescription(status.value)
    latest.value = statusData.latest || null
    sourceAge.value = statusData.source_age_seconds ?? null
    auditSummary.value = summary
    setLiveIndicatorData(indicators)
  } catch (error) {
    status.value = 'disconnected'
    connectionMessage.value = 'The local market-data service could not be reached.'
    errorMessage.value = error instanceof Error ? error.message : 'Could not load saved market data.'
  } finally {
    loading.value = false
  }
}

function statusDescription(value) {
  if (value === 'connected') return 'Yahoo stream is connected and the source quote is recent.'
  if (value === 'stale') return 'Connected, but waiting for a recent quote. The market may be closed.'
  if (value === 'connecting') return 'Connecting to Yahoo Finance…'
  return 'Yahoo Finance is unavailable. Saved observations and replay remain available.'
}

function closeSocket() {
  if (socketRetryTimer) window.clearTimeout(socketRetryTimer)
  socketRetryTimer = null
  if (!socket) return
  socket.onopen = null
  socket.onmessage = null
  socket.onerror = null
  socket.onclose = null
  socket.close()
  socket = null
}

function connectSocket() {
  if (socketRetryTimer) window.clearTimeout(socketRetryTimer)
  socketRetryTimer = null
  closeSocket()
  status.value = 'connecting'
  connectionMessage.value = 'Connecting to the local FastAPI market stream…'
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  socket = new WebSocket(`${protocol}//${window.location.host}/ws/market?symbol=${encodeURIComponent(selectedSymbol.value)}`)
  socket.onopen = () => {
    socketRetryDelay = 1000
    connectionMessage.value = 'Browser is connected to the local FastAPI stream.'
  }
  socket.onmessage = (message) => {
    let event
    try {
      event = JSON.parse(message.data)
    } catch {
      errorMessage.value = 'The market stream sent an unreadable event.'
      return
    }
    if (event.type === 'error') {
      status.value = 'disconnected'
      errorMessage.value = event.message || 'The market stream rejected this symbol.'
      return
    }
    if (event.type === 'resync_required') {
      loadDashboard()
      return
    }
    if (event.type === 'status') {
      status.value = event.status || 'disconnected'
      connectionMessage.value = event.error || statusDescription(status.value)
      source.value = event.source || source.value
      if (event.latest) latest.value = event.latest
      sourceAge.value = event.source_age_seconds ?? null
      if (event.summary) auditSummary.value = event.summary
      return
    }
    if (event.type === 'quote') {
      status.value = event.status?.status || 'connected'
      connectionMessage.value = statusDescription(status.value)
      source.value = event.source || source.value
      latest.value = event.observation
      sourceAge.value = 0
      updateLiveCandle(event.candle)
      updateLiveIndicator(event.indicator)
      if (event.status?.summary) auditSummary.value = event.status.summary
      return
    }
    if (event.type === 'candle_completed') {
      updateLiveCandle(event.candle)
      updateLiveIndicator(event.indicator)
    }
  }
  socket.onerror = () => {
    status.value = 'disconnected'
    connectionMessage.value = 'The browser could not reach the local FastAPI WebSocket.'
  }
  socket.onclose = () => {
    if (mode.value === 'live') {
      status.value = 'disconnected'
      connectionMessage.value = 'Browser connection closed. Retrying the local stream…'
      socketRetryTimer = window.setTimeout(connectSocket, socketRetryDelay)
      socketRetryDelay = Math.min(socketRetryDelay * 2, 15000)
    }
  }
}

function stopReplay() {
  if (replayTimer) window.clearInterval(replayTimer)
  replayTimer = null
  replayPlaying.value = false
}

function resetReplay() {
  stopReplay()
  replayIndex.value = -1
  latest.value = null
  sourceAge.value = null
  replayMessage.value = replayEvents.value.length
    ? `${replayEvents.value.length} recorded events are ready. Play or step through them.`
    : 'No saved observations are available for this symbol yet.'
  setChartData([])
}

async function loadReplay() {
  closeSocket()
  stopReplay()
  indicatorRows.value = []
  indicatorSignals.value = []
  renderLiveIndicators()
  mode.value = 'replay'
  await nextTick()
  if (!chart) initializeChart()
  status.value = 'replay'
  errorMessage.value = ''
  loading.value = true
  try {
    const response = await fetch(`${API_BASE}/replay?symbol=${encodeURIComponent(selectedSymbol.value)}&limit=1000`)
    const data = await readJson(response)
    source.value = data.source
    replayEvents.value = data.events || []
    resetReplay()
  } catch (error) {
    replayEvents.value = []
    replayMessage.value = 'Saved replay data could not be loaded.'
    errorMessage.value = error instanceof Error ? error.message : 'Replay request failed.'
  } finally {
    loading.value = false
  }
}

function applyReplayEvent(event) {
  if (event.kind === 'observation') {
    latest.value = {
      symbol: selectedSymbol.value,
      source: source.value,
      source_timestamp: event.source_timestamp,
      received_at: event.received_at,
      price: event.price,
      revision: event.revision,
      day_volume: event.day_volume,
      last_size: event.last_size,
      out_of_order: false,
      late: !event.candle_applied,
    }
  }
  if (event.candle_applied && event.candle) {
    const candles = new Map(chartCandles.value.map((candle) => [Number(candle.time), candle]))
    candles.set(Number(event.candle.time), event.candle)
    setChartData([...candles.values()])
  }
  if (event.kind === 'candle_completed' && event.candle) {
    const candles = new Map(chartCandles.value.map((candle) => [Number(candle.time), candle]))
    candles.set(Number(event.candle.time), event.candle)
    setChartData([...candles.values()])
  }
  setSourceAge()
  replayMessage.value = `Event ${replayIndex.value + 1} of ${replayEvents.value.length} · received ${displayedReceipt.value}`
}

function stepReplay() {
  if (replayIndex.value + 1 >= replayEvents.value.length) {
    stopReplay()
    replayMessage.value = 'Replay reached the end of the saved event sequence.'
    return
  }
  replayIndex.value += 1
  applyReplayEvent(replayEvents.value[replayIndex.value])
}

function playReplay() {
  if (!replayEvents.value.length) return
  if (replayIndex.value + 1 >= replayEvents.value.length) resetReplay()
  if (replayTimer) return
  replayMessage.value = 'Playing saved events in recorded receive order; source and receipt timestamps stay visible.'
  replayPlaying.value = true
  replayTimer = window.setInterval(() => {
    if (replayIndex.value + 1 >= replayEvents.value.length) {
      stopReplay()
      replayMessage.value = 'Replay reached the end of the saved event sequence.'
      return
    }
    stepReplay()
  }, 700)
}

async function switchToLive() {
  if (mode.value === 'live') return
  stopReplay()
  mode.value = 'live'
  await nextTick()
  if (!chart) initializeChart()
  await loadDashboard()
  connectSocket()
}

function removeLiveChart() {
  chart?.remove()
  chart = null
  candleSeries = null
  volumeSeries = null
  sma20Series = null
  sma50Series = null
  signalMarkers = null
}

function resizeLiveChart() {
  if (!chart || !chartHost.value?.isConnected) return
  chart.resize(
    Math.max(1, chartHost.value.clientWidth),
    chartHost.value.clientHeight || 460,
  )
}

function initializeChart() {
  if (!chartHost.value || chart) return
  chart = createChart(chartHost.value, {
    width: Math.max(1, chartHost.value.clientWidth),
    height: chartHost.value.clientHeight || 460,
    layout: {
      background: { type: 'solid', color: '#101820' },
      textColor: '#a9b6c4',
      fontFamily: 'Inter, ui-sans-serif, system-ui, sans-serif',
      fontSize: 12,
      attributionLogo: true,
    },
    grid: {
      vertLines: { color: 'rgba(142, 161, 180, 0.10)' },
      horzLines: { color: 'rgba(142, 161, 180, 0.10)' },
    },
    rightPriceScale: {
      borderColor: 'rgba(142, 161, 180, 0.22)',
      scaleMargins: { top: 0.08, bottom: 0.27 },
    },
    timeScale: {
      borderColor: 'rgba(142, 161, 180, 0.22)',
      timeVisible: true,
      secondsVisible: false,
      rightOffset: 5,
    },
    localization: { locale: 'en-US' },
    crosshair: { vertLine: { color: 'rgba(126, 151, 173, 0.55)' }, horzLine: { color: 'rgba(126, 151, 173, 0.55)' } },
  })
  candleSeries = chart.addSeries(CandlestickSeries, {
    upColor: '#48b995',
    downColor: '#e96a74',
    borderVisible: false,
    wickUpColor: '#48b995',
    wickDownColor: '#e96a74',
    priceLineVisible: true,
  })
  volumeSeries = chart.addSeries(HistogramSeries, {
    priceScaleId: 'volume',
    priceFormat: { type: 'volume' },
    lastValueVisible: false,
    priceLineVisible: false,
    base: 0,
  })
  chart.priceScale('volume').applyOptions({
    scaleMargins: { top: 0.79, bottom: 0.02 },
    borderVisible: false,
  })
  sma20Series = chart.addSeries(LineSeries, {
    color: '#f4c66a', lineWidth: 2, title: 'SMA 20',
    lastValueVisible: false, priceLineVisible: false,
  })
  sma50Series = chart.addSeries(LineSeries, {
    color: '#9f8be8', lineWidth: 2, title: 'SMA 50',
    lastValueVisible: false, priceLineVisible: false,
  })
  signalMarkers = createSeriesMarkers(candleSeries, [])
  renderLiveIndicators()
}

async function selectMode(value) {
  if (value === 'historical') {
    if (mode.value === 'historical') return
    closeSocket()
    stopReplay()
    removeLiveChart()
    mode.value = 'historical'
    return
  }
  if (value === 'replay') {
    if (mode.value === 'historical') removeLiveChart()
    await loadReplay()
    return
  }
  switchToLive()
}

watch(selectedSymbol, async () => {
  if (mode.value === 'historical') return
  if (mode.value === 'replay') await loadReplay()
  else {
    await loadDashboard()
    connectSocket()
  }
})

watch([showSma20, showSma50], renderLiveIndicators)

onMounted(async () => {
  initializeChart()
  window.addEventListener('resize', resizeLiveChart)
  await loadDashboard()
  connectSocket()
  ageTimer = window.setInterval(setSourceAge, 1000)
})

onBeforeUnmount(() => {
  closeSocket()
  stopReplay()
  if (ageTimer) window.clearInterval(ageTimer)
  window.removeEventListener('resize', resizeLiveChart)
  removeLiveChart()
})
</script>

<template>
  <main class="market-workstation">
    <header class="market-heading">
      <div>
        <p class="market-eyebrow">Market data workstation · coursework demo</p>
        <h1>Market Pulse</h1>
        <p class="market-subtitle">Yahoo Finance observations streamed through your local FastAPI service.</p>
      </div>
      <div class="market-source-tag">No trading or order execution</div>
    </header>

    <section class="market-controls" aria-label="Market chart controls">
      <label class="market-symbol-control" for="market-symbol">
        <span>Instrument</span>
        <select id="market-symbol" v-model="selectedSymbol" :disabled="loading">
          <option v-for="symbol in symbols" :key="symbol" :value="symbol">{{ symbol }}</option>
        </select>
      </label>

      <div class="market-mode-control" role="group" aria-label="Data mode">
        <button type="button" :aria-pressed="mode === 'live'" @click="selectMode('live')">Live feed</button>
        <button type="button" :aria-pressed="mode === 'historical'" @click="selectMode('historical')">Historical analysis</button>
        <button type="button" :aria-pressed="mode === 'replay'" @click="selectMode('replay')">Replay</button>
      </div>

      <div v-if="mode !== 'historical'" class="market-interval"><span>Bar interval</span><strong>1 minute</strong></div>
      <button v-if="mode === 'live'" class="market-refresh" type="button" :disabled="loading" @click="loadDashboard">
        {{ loading ? 'Refreshing…' : 'Refresh saved data' }}
      </button>
    </section>

    <MarketHistoricalAnalysis v-if="mode === 'historical'" :symbol="selectedSymbol" />

    <template v-else>
    <p v-if="errorMessage" class="market-error" role="alert">{{ errorMessage }}</p>

    <section class="market-quote-strip" aria-label="Current market quote">
      <article class="market-metric market-price-metric">
        <span>{{ mode === 'replay' ? 'Recorded price' : 'Latest received price' }}</span>
        <strong>{{ latestPrice }}</strong>
        <small>{{ selectedSymbol }}</small>
      </article>
      <article class="market-metric">
        <span>Feed status</span>
        <strong class="market-status" :class="`is-${statusClass}`">
          <i aria-hidden="true"></i>{{ statusLabel }}
        </strong>
        <small>{{ connectionMessage }}</small>
      </article>
      <article class="market-metric">
        <span>Source-data age</span>
        <strong>{{ ageLabel }}</strong>
        <small>Source timestamp: {{ displayedTimestamp }}</small>
      </article>
      <article class="market-metric">
        <span>Data source</span>
        <strong>{{ mode === 'replay' ? 'Recorded Yahoo data' : 'Yahoo Finance' }}</strong>
        <small>Received by local FastAPI · {{ displayedReceipt }}</small>
      </article>
    </section>

    <section v-if="mode === 'replay'" class="market-replay-panel" aria-label="Recorded market replay">
      <div class="market-replay-copy">
        <span class="replay-pill">RECORDED DATA</span>
        <strong>Replay saved observations</strong>
        <p>{{ replayMessage }}</p>
      </div>
      <div class="market-replay-actions">
        <button type="button" :disabled="!replayEvents.length || replayPlaying" @click="playReplay">Play</button>
        <button type="button" :disabled="!replayEvents.length || !replayPlaying" @click="stopReplay">Pause</button>
        <button type="button" :disabled="!replayEvents.length" @click="stepReplay">Step</button>
        <button type="button" :disabled="!replayEvents.length" @click="resetReplay">Restart</button>
      </div>
      <div class="market-replay-count">{{ replayIndex + 1 }} / {{ replayEvents.length }}</div>
    </section>

    <section class="market-chart-card" aria-label="One-minute price and volume chart">
      <div class="market-chart-heading">
        <div>
          <h2>{{ selectedSymbol }} · 1 minute</h2>
          <p>Candles show open, high, low, and close. Volume uses provider-reported increments only.</p>
        </div>
        <div class="market-chart-legend" aria-label="Chart legend">
          <span><i class="legend-up"></i> Up candle</span>
          <span><i class="legend-down"></i> Down candle</span>
          <span><i class="legend-volume"></i> Volume</span>
          <span class="legend-sma20">SMA 20</span>
          <span class="legend-sma50">SMA 50</span>
        </div>
      </div>
      <div class="market-live-indicator-controls" role="group" aria-label="Live chart indicators">
        <label><input v-model="showSma20" type="checkbox" /> Show SMA 20</label>
        <label><input v-model="showSma50" type="checkbox" /> Show SMA 50</label>
        <span v-if="indicatorRows.at(-1)?.provisional" class="indicator-provisional-tag">Current SMA values are provisional</span>
        <span v-else class="indicator-definition">Calculated from completed one-minute closes</span>
      </div>
      <div ref="chartHost" class="market-chart-host" role="img" :aria-label="`${selectedSymbol} one-minute candlestick and trading volume chart`"></div>
      <div class="market-ohlc-strip" aria-label="Latest candle open, high, low, and close">
        <span><small>Open</small><strong>{{ currentCandle ? currentCandle.open.toFixed(2) : '—' }}</strong></span>
        <span><small>High</small><strong>{{ currentCandle ? currentCandle.high.toFixed(2) : '—' }}</strong></span>
        <span><small>Low</small><strong>{{ currentCandle ? currentCandle.low.toFixed(2) : '—' }}</strong></span>
        <span><small>Close</small><strong>{{ currentCandle ? currentCandle.close.toFixed(2) : '—' }}</strong></span>
      </div>
      <div v-if="!chartCandles.length" class="market-chart-empty">
        <strong>{{ mode === 'replay' ? 'Step through recorded data' : 'Waiting for saved Yahoo observations' }}</strong>
        <span>No sample prices are shown. A bar appears only after a valid provider observation is received and stored.</span>
      </div>
      <footer class="market-chart-footer">
        <span>{{ chartCandles.length }} saved minute bars · volume gaps are left blank</span>
        <span v-if="currentCandle">Latest candle {{ currentCandle.complete ? 'complete' : 'in progress' }} · revision {{ currentCandle.revision }}</span>
      </footer>
      <p v-if="currentCandle?.volume_status !== 'complete'" class="market-volume-note">
        {{ currentCandle?.volume_status === 'partial' ? 'Latest candle volume is partial; missing provider increments are omitted.' : 'Latest candle has no complete provider volume value.' }}
      </p>
      <p v-if="indicatorRows.length < 50" class="market-indicator-warmup" role="status">SMA 50 and finalized crossover signals appear after 50 completed one-minute candles have been saved.</p>
    </section>

    <section class="market-live-signals" aria-label="Finalized live crossover history">
      <div><h2>Finalized crossover signals</h2><p>Incomplete candles may show provisional SMA values, but cannot create finalized signals.</p></div>
      <p v-if="!indicatorSignals.length">No finalized 20/50 crossover is available yet.</p>
      <ol v-else><li v-for="signal in indicatorSignals.slice(-12).reverse()" :key="`${signal.time}-${signal.type}`" :class="`signal-${signal.type}`">
        <strong>{{ signal.type === 'bullish' ? 'Bullish' : 'Bearish' }} · {{ new Date(Number(signal.time) * 1000).toISOString() }}</strong>
        <span>SMA 20 {{ Number(signal.short_sma).toFixed(2) }} · SMA 50 {{ Number(signal.long_sma).toFixed(2) }}</span>
      </li></ol>
    </section>

    <section class="market-details-grid">
      <article class="market-info-card">
        <h2>Current observation</h2>
        <dl>
          <div><dt>Source time</dt><dd>{{ displayedTimestamp }}</dd></div>
          <div><dt>Backend receipt</dt><dd>{{ displayedReceipt }}</dd></div>
          <div><dt>Quote revision</dt><dd>{{ latest?.revision ?? '—' }}</dd></div>
          <div><dt>Duplicate receipts</dt><dd>{{ latest?.duplicate_count ?? '—' }}</dd></div>
          <div><dt>Out of order / late</dt><dd>{{ latest ? `${latest.out_of_order ? 'Yes' : 'No'} / ${latest.late ? 'Yes' : 'No'}` : '—' }}</dd></div>
        </dl>
      </article>
      <article class="market-info-card">
        <h2>Local audit store</h2>
        <dl>
          <div><dt>Unique observations</dt><dd>{{ auditSummary?.observation_count ?? '—' }}</dd></div>
          <div><dt>Duplicate receipts</dt><dd>{{ auditSummary?.duplicate_receipts ?? '—' }}</dd></div>
          <div><dt>Out-of-order events</dt><dd>{{ auditSummary?.out_of_order_count ?? '—' }}</dd></div>
          <div><dt>Late events</dt><dd>{{ auditSummary?.late_count ?? '—' }}</dd></div>
          <div><dt>Stored candles</dt><dd>{{ auditSummary?.candle_count ?? '—' }}</dd></div>
        </dl>
      </article>
    </section>
    </template>

    <p class="market-disclaimer">
      Classroom market-data demonstration only. Yahoo streaming availability and timing can vary, especially outside market hours.
      Live and historical charts contain market data; paper backtest results are hypothetical and do not predict future results. This workstation does not connect to a broker or place trades. Recorded replay does not verify the current live feed.
    </p>
    <p class="market-attribution">Charting by <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView Lightweight Charts™</a></p>
  </main>
</template>
