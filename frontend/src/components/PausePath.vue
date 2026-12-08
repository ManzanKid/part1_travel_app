<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  BREATHING_CYCLE_MS,
  BREATHING_CYCLES,
  BREATHING_DURATION_MS,
  BREATHING_PHASES,
  STOP_STEPS,
  STOP_STEP_DURATION_MS,
  breathingCue,
  containsObviousCrisisLanguage,
  stopCue,
} from '../pausepathRules.mjs'

const screen = ref('home')
const returnScreen = ref('home')
const simplerView = ref(false)

const scenario = ref('')
const saveConversationConsent = ref(false)
const personalizationConsent = ref(false)
const suggestionPending = ref(false)
const suggestion = ref(null)
const suggestionSource = ref('mock')
const suggestionError = ref('')
const conversationError = ref('')
const conversationSaved = ref(false)

const historyLoading = ref(false)
const historyError = ref('')
const sessions = ref([])
const conversations = ref([])
const lastSkillId = ref(null)
const deletingId = ref('')

const activeSkillId = ref('')
const activeElapsedMs = ref(0)
const stopStepIndex = ref(0)
const stopStepElapsedMs = ref(0)
const paused = ref(false)
const pauseNote = ref('')
const sessionStartedAt = ref('')
const sessionFinishedAt = ref('')
const sessionDurationMs = ref(0)
const sessionStatus = ref('stopped')
const sessionSaved = ref(false)
const sessionSaving = ref(false)
const sessionError = ref('')
const sessionNotice = ref('')

let timerHandle = null
let lastTickAt = null

const currentCue = computed(() => {
  if (activeSkillId.value === 'breathing') return breathingCue(activeElapsedMs.value)
  if (activeSkillId.value === 'stop') {
    return {
      ...stopCue(stopStepIndex.value, stopStepElapsedMs.value),
      stepCount: STOP_STEPS.length,
    }
  }
  return null
})

const exerciseProgress = computed(() => {
  if (activeSkillId.value === 'breathing') {
    return `${currentCue.value?.cycle ?? BREATHING_CYCLES} of ${BREATHING_CYCLES} cycles`
  }
  if (activeSkillId.value === 'stop') {
    return `Step ${currentCue.value?.step ?? 1} of ${STOP_STEPS.length}`
  }
  return ''
})

const breathingCyclesComplete = computed(() =>
  Math.floor(Math.min(activeElapsedMs.value, BREATHING_DURATION_MS) / BREATHING_CYCLE_MS),
)

const breathingVisualStyle = computed(() => {
  if (simplerView.value) return { '--breath-scale': '0.94' }

  const cyclePosition = activeElapsedMs.value % BREATHING_CYCLE_MS
  const inhaleDuration = BREATHING_PHASES[0].durationMs
  const isInhaling = cyclePosition < inhaleDuration
  const phaseElapsed = isInhaling ? cyclePosition : cyclePosition - inhaleDuration
  const phaseDuration = isInhaling ? inhaleDuration : BREATHING_PHASES[1].durationMs
  const progress = phaseElapsed / phaseDuration
  const scale = isInhaling ? 0.88 + progress * 0.18 : 1.06 - progress * 0.18

  return { '--breath-scale': String(scale) }
})

function readLocalSimplerView() {
  try {
    simplerView.value = window.localStorage.getItem('pausepath-simpler-view') === 'true'
  } catch {
    simplerView.value = false
  }
}

async function requestJson(path, options = {}) {
  const response = await fetch(path, options)
  const data = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(data.detail || 'PausePath could not complete that request.')
  return data
}

function jsonOptions(method, body) {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
}

async function loadPreferences() {
  try {
    const data = await requestJson('/api/pausepath/preferences')
    simplerView.value = Boolean(data.simpler_view)
    try {
      window.localStorage.setItem('pausepath-simpler-view', String(simplerView.value))
    } catch {
      // The local display control still works if browser storage is unavailable.
    }
  } catch {
    // PausePath remains usable without the backend preference endpoint.
  }
}

async function toggleSimplerView() {
  simplerView.value = !simplerView.value
  try {
    window.localStorage.setItem('pausepath-simpler-view', String(simplerView.value))
  } catch {
    // The in-memory setting remains active for this visit.
  }
  try {
    await requestJson('/api/pausepath/preferences', jsonOptions('PUT', {
      simpler_view: simplerView.value,
    }))
  } catch {
    // Simpler view is a local interface control and does not depend on persistence.
  }
}

async function loadHistory() {
  historyLoading.value = true
  historyError.value = ''
  try {
    const data = await requestJson('/api/pausepath/history')
    sessions.value = data.sessions || []
    conversations.value = data.conversations || []
    lastSkillId.value = data.last_skill_id || null
  } catch {
    historyError.value = 'Saved history is unavailable right now. You can still use either exercise.'
  } finally {
    historyLoading.value = false
  }
}

async function openHistory() {
  screen.value = 'history'
  await loadHistory()
}

function openCrisisInformation() {
  if (screen.value === 'crisis') return
  if (screen.value === 'exercise' && !paused.value) {
    pauseExercise('crisis')
  }
  returnScreen.value = screen.value
  screen.value = 'crisis'
}

function closeCrisisInformation() {
  screen.value = returnScreen.value || 'home'
  returnScreen.value = 'home'
}

function stopTimer() {
  if (timerHandle !== null) window.clearInterval(timerHandle)
  timerHandle = null
  lastTickAt = null
}

function finishExercise(status) {
  stopTimer()
  paused.value = false
  pauseNote.value = ''
  sessionFinishedAt.value = new Date().toISOString()
  sessionDurationMs.value = Math.max(0, Math.round(activeElapsedMs.value))
  sessionStatus.value = status
  sessionSaved.value = false
  sessionSaving.value = false
  sessionError.value = ''
  sessionNotice.value = ''
  screen.value = 'complete'
}

function advanceClock(now = performance.now()) {
  if (lastTickAt === null || paused.value || screen.value !== 'exercise') return
  const delta = Math.max(0, now - lastTickAt)
  lastTickAt = now
  activeElapsedMs.value += delta

  if (activeSkillId.value === 'breathing') {
    if (activeElapsedMs.value >= BREATHING_DURATION_MS) {
      activeElapsedMs.value = BREATHING_DURATION_MS
      finishExercise('completed')
    }
    return
  }

  stopStepElapsedMs.value += delta
  while (stopStepElapsedMs.value >= STOP_STEP_DURATION_MS && screen.value === 'exercise') {
    stopStepElapsedMs.value -= STOP_STEP_DURATION_MS
    if (stopStepIndex.value >= STOP_STEPS.length - 1) {
      finishExercise('completed')
      return
    }
    stopStepIndex.value += 1
  }
}

function startTimer() {
  stopTimer()
  lastTickAt = performance.now()
  timerHandle = window.setInterval(() => advanceClock(performance.now()), 100)
}

async function beginExercise(skillId) {
  if (skillId !== 'breathing' && skillId !== 'stop') return
  activeSkillId.value = skillId
  activeElapsedMs.value = 0
  stopStepIndex.value = 0
  stopStepElapsedMs.value = 0
  paused.value = false
  pauseNote.value = ''
  sessionStartedAt.value = ''
  sessionFinishedAt.value = ''
  sessionDurationMs.value = 0
  sessionStatus.value = 'stopped'
  sessionSaved.value = false
  sessionError.value = ''
  sessionNotice.value = ''
  screen.value = 'exercise'
  await nextTick()
  if (screen.value !== 'exercise') return
  sessionStartedAt.value = new Date().toISOString()
  startTimer()
}

function pauseExercise(reason = 'user') {
  if (screen.value !== 'exercise' || paused.value) return
  advanceClock()
  if (screen.value !== 'exercise') return
  stopTimer()
  paused.value = true
  pauseNote.value = reason === 'background'
    ? 'The exercise paused because this tab became inactive.'
    : reason === 'crisis'
      ? 'The exercise is paused while you view crisis information.'
      : 'Paused. Resume when you are ready.'
}

function resumeExercise() {
  if (screen.value !== 'exercise' || !paused.value) return
  paused.value = false
  pauseNote.value = ''
  startTimer()
}

function leaveExercise() {
  if (screen.value === 'crisis' && returnScreen.value === 'exercise') {
    returnScreen.value = 'home'
    finishExercise('stopped')
    return
  }
  if (screen.value !== 'exercise') {
    screen.value = 'home'
    return
  }
  advanceClock()
  if (screen.value === 'exercise') finishExercise('stopped')
}

function nextStopStep() {
  if (paused.value || screen.value !== 'exercise' || activeSkillId.value !== 'stop') return
  advanceClock()
  if (screen.value !== 'exercise') return
  if (stopStepIndex.value >= STOP_STEPS.length - 1) {
    finishExercise('completed')
    return
  }
  stopStepIndex.value += 1
  stopStepElapsedMs.value = 0
}

async function saveSession() {
  if (sessionSaved.value || sessionSaving.value || !sessionStartedAt.value || !sessionFinishedAt.value) return
  sessionSaving.value = true
  sessionError.value = ''
  sessionNotice.value = ''
  try {
    await requestJson('/api/pausepath/sessions', jsonOptions('POST', {
      skill_id: activeSkillId.value,
      started_at: sessionStartedAt.value,
      finished_at: sessionFinishedAt.value,
      duration_ms: sessionDurationMs.value,
      status: sessionStatus.value,
    }))
    sessionSaved.value = true
    sessionNotice.value = 'This session was saved to your local history.'
    lastSkillId.value = activeSkillId.value
    await loadHistory()
  } catch {
    sessionError.value = 'This session could not be saved. You can continue without saving.'
  } finally {
    sessionSaving.value = false
  }
}

async function askForSuggestion() {
  const fictionalScenario = scenario.value.trim()
  const shouldSaveConversation = saveConversationConsent.value
  const shouldUsePersonalization = personalizationConsent.value
  suggestion.value = null
  suggestionSource.value = 'mock'
  suggestionError.value = ''
  conversationError.value = ''
  conversationSaved.value = false
  if (!fictionalScenario) {
    suggestionError.value = 'Enter a short fictional scenario, or choose an exercise directly.'
    return
  }
  if (containsObviousCrisisLanguage(fictionalScenario)) {
    suggestionError.value = 'The optional suggestion was skipped for this fictional input.'
    openCrisisInformation()
    return
  }

  suggestionPending.value = true
  try {
    const data = await requestJson('/api/pausepath/recommend', jsonOptions('POST', {
      scenario: fictionalScenario,
      personalization_consent: shouldUsePersonalization,
    }))
    if (data.crisis_info) {
      suggestionError.value = 'The optional suggestion was skipped for this fictional input.'
      openCrisisInformation()
      return
    }
    if (data.skill_id !== 'breathing' && data.skill_id !== 'stop') {
      throw new Error('invalid suggestion')
    }
    suggestion.value = data.skill_id
    suggestionSource.value = data.source || 'mock'
    if (shouldSaveConversation) {
      try {
        await requestJson('/api/pausepath/conversations', jsonOptions('POST', {
          scenario: fictionalScenario,
          skill_id: data.skill_id,
        }))
        conversationSaved.value = true
        await loadHistory()
      } catch {
        conversationError.value = 'The suggestion is available, but the fictional exchange could not be saved.'
      }
    }
  } catch {
    suggestionError.value = 'Suggestions are unavailable. You can choose either activity normally.'
  } finally {
    suggestionPending.value = false
  }
}

function useSuggestion() {
  if (suggestion.value) beginExercise(suggestion.value)
}

async function deleteSavedItem(kind, id) {
  if (!id || deletingId.value) return
  deletingId.value = id
  historyError.value = ''
  try {
    const path = kind === 'session'
      ? `/api/pausepath/sessions/${encodeURIComponent(id)}`
      : `/api/pausepath/conversations/${encodeURIComponent(id)}`
    await requestJson(path, { method: 'DELETE' })
    await loadHistory()
  } catch {
    historyError.value = 'That saved item could not be deleted.'
  } finally {
    deletingId.value = ''
  }
}

async function deleteAllHistory() {
  if (!window.confirm('Delete all saved PausePath sessions and fictional conversations?')) return
  historyError.value = ''
  try {
    await requestJson('/api/pausepath/history', { method: 'DELETE' })
    await loadHistory()
  } catch {
    historyError.value = 'Saved history could not be deleted.'
  }
}

function formatDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

function formatDuration(durationMs) {
  const seconds = Math.max(0, Math.round(Number(durationMs || 0) / 1_000))
  return `${seconds} ${seconds === 1 ? 'second' : 'seconds'}`
}

function handleVisibilityChange() {
  if (document.hidden && screen.value === 'exercise' && !paused.value) {
    pauseExercise('background')
  }
}

onMounted(() => {
  readLocalSimplerView()
  loadPreferences()
  loadHistory()
  document.addEventListener('visibilitychange', handleVisibilityChange)
})

onBeforeUnmount(() => {
  stopTimer()
  document.removeEventListener('visibilitychange', handleVisibilityChange)
})
</script>

<template>
  <main class="pausepath-page" :class="{ 'simpler-view': simplerView }">
    <header class="pausepath-header">
      <div class="brand-block">
        <div class="brand-lockup">
          <span class="brand-mark" aria-hidden="true"><span></span></span>
          <div>
            <p class="pausepath-eyebrow">A little room to pause</p>
            <h1>PausePath</h1>
          </div>
        </div>
        <p class="pausepath-disclaimer">
          Coursework prototype for fictional scenarios only. Not therapy, diagnosis, crisis monitoring, or a real mental health support service.
        </p>
      </div>
      <div class="pausepath-persistent-controls" role="group" aria-label="PausePath controls">
        <button class="pausepath-button crisis-button" type="button" @click="openCrisisInformation">
          <span class="button-symbol" aria-hidden="true">＋</span> Crisis information
        </button>
        <button class="pausepath-button leave-button" type="button" @click="leaveExercise">Stop / Leave</button>
        <button
          class="pausepath-button simpler-button"
          type="button"
          :aria-pressed="simplerView"
          @click="toggleSimplerView"
        >Simpler view: {{ simplerView ? 'On' : 'Off' }}</button>
      </div>
    </header>

    <p class="pausepath-safety-note">
      Fictional coursework use only. PausePath does not monitor users or provide emergency assistance.
    </p>

    <section v-if="screen === 'home'" class="home-screen" aria-labelledby="pausepath-home-title">
      <div class="welcome-hero">
        <p class="section-kicker">A small pause can be enough</p>
        <h2 id="pausepath-home-title">Take a moment for yourself.</h2>
        <p>Choose a short guided exercise. There is no right way to begin, and you can pause or leave at any time.</p>
      </div>

      <div class="skill-options">
        <article class="skill-choice breathing-choice">
          <div class="skill-card-topline">
            <span class="skill-duration">About 1 minute</span><span class="skill-number">01</span>
          </div>
          <div class="skill-art breathing-art" aria-hidden="true">
            <span class="breathing-art-ring"></span><span class="breathing-art-core"></span>
          </div>
          <div class="skill-copy">
            <p class="section-kicker">Breathe slowly</p>
            <h3>4–6 Breathing</h3>
            <p>Six gentle cycles: breathe in for four seconds, then out for six.</p>
          </div>
          <button class="pausepath-button primary skill-start" type="button" @click="beginExercise('breathing')">
            Start breathing <span aria-hidden="true">→</span>
          </button>
        </article>

        <article class="skill-choice stop-choice">
          <div class="skill-card-topline">
            <span class="skill-duration">About 1 minute</span><span class="skill-number">02</span>
          </div>
          <div class="skill-art stop-art" aria-hidden="true">
            <span v-for="index in STOP_STEPS.length" :key="index" class="stop-art-dot"></span>
          </div>
          <div class="skill-copy">
            <p class="section-kicker">Pause and notice</p>
            <h3>STOP</h3>
            <p>Move through four short prompts, one step at a time, at your own pace.</p>
          </div>
          <button class="pausepath-button primary skill-start" type="button" @click="beginExercise('stop')">
            Start STOP <span aria-hidden="true">→</span>
          </button>
        </article>
      </div>

      <div class="home-utility-row">
        <p v-if="lastSkillId" class="personalized-context">
          Your last saved activity was <strong>{{ lastSkillId === 'breathing' ? '4–6 Breathing' : 'STOP' }}</strong>. Repeat it whenever you like.
        </p>
        <p v-else>Choose what feels useful. You can ignore any suggestion.</p>
        <div class="pausepath-secondary-actions">
          <button class="pausepath-button quiet-button" type="button" @click="openHistory">View saved history</button>
          <button v-if="lastSkillId" class="pausepath-button quiet-button" type="button" @click="beginExercise(lastSkillId)">
            Repeat last saved activity
          </button>
        </div>
      </div>

      <section class="choose-help" aria-labelledby="help-choose-title">
        <div class="ai-section-heading">
          <span class="ai-orbit" aria-hidden="true"><span></span></span>
          <div>
            <p class="section-kicker">Optional support</p>
            <h3 id="help-choose-title">Help me choose</h3>
          </div>
          <span class="optional-label">Optional</span>
        </div>
        <p class="ai-intro">Share a short fictional scenario for a limited, optional activity suggestion. Peer-testing suggestions are mocked by default; live OpenRouter calls require an explicit backend setting.</p>
        <form class="scenario-form" @submit.prevent="askForSuggestion">
          <label for="pausepath-scenario">Short fictional scenario</label>
          <textarea
            id="pausepath-scenario"
            v-model="scenario"
            maxlength="160"
            rows="3"
            placeholder="For example: A fictional student feels rushed before a presentation."
            :disabled="suggestionPending"
          ></textarea>
          <div class="form-hints">
            <small>{{ scenario.length }}/160 characters. Do not enter real personal information.</small>
            <small>A limited phrase check may bypass a suggestion. It can miss or overflag wording and does not assess risk.</small>
          </div>
          <label class="consent-option">
            <input v-model="personalizationConsent" type="checkbox" :disabled="suggestionPending" />
            <span>Use my saved preferences and activity history for this suggestion (optional).</span>
          </label>
          <p class="personalization-note">
            If selected, live evaluation sends only the Simpler view setting and up to five saved activity skill/status values. The default mock uses this summary locally. Saved fictional conversations and their text are never included.
          </p>
          <label class="consent-option">
            <input v-model="saveConversationConsent" type="checkbox" :disabled="suggestionPending" />
            <span>Save this fictional exchange to history if a suggestion is returned.</span>
          </label>
          <div class="ai-form-actions">
            <button class="pausepath-button primary" type="submit" :disabled="suggestionPending">
              <span v-if="suggestionPending" class="loading-spinner" aria-hidden="true"></span>
              {{ suggestionPending ? 'Preparing suggestion…' : 'Get an optional suggestion' }}
            </button>
            <span class="quiet-note">You can also choose either exercise directly.</span>
          </div>
        </form>
        <p v-if="suggestionPending" class="pausepath-status loading-status" role="status">
          Preparing a suggestion. Crisis information remains available at the top of this page.
        </p>
        <p v-if="suggestionError" class="pausepath-error" role="alert">{{ suggestionError }}</p>
        <p v-if="conversationError" class="pausepath-error" role="alert">{{ conversationError }}</p>
        <p v-if="conversationSaved" class="pausepath-status" role="status">The fictional exchange was saved with your consent.</p>
        <div v-if="suggestion" class="suggestion-result" role="status">
          <div>
            <p class="section-kicker">
              {{ suggestionSource === 'openrouter' ? 'Free OpenRouter model suggestion' : suggestionSource === 'mock_limit' ? 'Mock suggestion · live call limit reached' : 'Mock suggestion for peer testing' }}
            </p>
            <h4>{{ suggestion === 'breathing' ? '4–6 Breathing' : 'STOP' }}</h4>
            <p>This is not a clinical assessment. You can ignore this suggestion and choose either activity.</p>
          </div>
          <button class="pausepath-button primary" type="button" @click="useSuggestion">
            Start suggested activity <span aria-hidden="true">→</span>
          </button>
        </div>
      </section>
    </section>

    <section v-else-if="screen === 'exercise'" class="exercise-screen" aria-labelledby="exercise-title">
      <div class="exercise-heading">
        <p class="section-kicker">{{ activeSkillId === 'breathing' ? 'A guided breathing pause' : 'A mindful pause' }}</p>
        <h2 id="exercise-title">{{ activeSkillId === 'breathing' ? '4–6 Breathing' : 'STOP' }}</h2>
        <p v-if="activeSkillId === 'breathing'">Let the circle guide the pace. There is nothing to get exactly right.</p>
        <p v-else>Take each prompt in order, and move on whenever you are ready.</p>
      </div>

      <div v-if="activeSkillId === 'breathing'" class="breathing-experience">
        <div
          class="breathing-orb"
          :style="breathingVisualStyle"
          role="group"
          :aria-label="paused ? 'Breathing exercise paused' : currentCue?.instruction + ', ' + currentCue?.secondsRemaining + ' seconds'"
        >
          <div class="breathing-orb-content">
            <span class="breathing-phase">{{ paused ? 'Paused' : currentCue?.phase }}</span>
            <strong v-if="!paused" class="breathing-countdown">{{ currentCue?.secondsRemaining }}</strong>
            <span class="breathing-caption">{{ paused ? 'Resume when you are ready' : 'seconds' }}</span>
          </div>
        </div>
        <div
          class="cycle-progress"
          role="progressbar"
          aria-label="Breathing exercise progress"
          :aria-valuemin="0"
          :aria-valuemax="BREATHING_CYCLES"
          :aria-valuenow="breathingCyclesComplete"
          :aria-valuetext="breathingCyclesComplete + ' of ' + BREATHING_CYCLES + ' full cycles completed'"
        >
          <span
            v-for="index in BREATHING_CYCLES"
            :key="index"
            class="cycle-dot"
            :class="{ complete: index <= breathingCyclesComplete, current: index === currentCue?.cycle && !paused }"
            aria-hidden="true"
          ></span>
        </div>
        <p class="cycle-label">Cycle {{ currentCue?.cycle }} of {{ BREATHING_CYCLES }} <span>·</span> about 60 seconds</p>
        <p class="breathing-cue-text" aria-live="polite" aria-atomic="true">
          {{ paused ? 'Paused' : currentCue?.instruction }}
        </p>
      </div>

      <div v-else class="stop-experience">
        <ol class="stop-step-list" aria-label="STOP exercise progress">
          <li
            v-for="(step, index) in STOP_STEPS"
            :key="step.id"
            :class="{ complete: index < stopStepIndex, current: index === stopStepIndex }"
            :aria-current="index === stopStepIndex ? 'step' : undefined"
          >
            <span>{{ index + 1 }}</span>
            <span class="stop-step-name">{{ step.id === 'step-back' ? 'Step back' : step.id === 'observe' ? 'Observe' : step.id === 'proceed' ? 'Proceed' : 'Stop' }}</span>
          </li>
        </ol>
        <div class="stop-instruction-card">
          <p class="section-kicker">Step {{ currentCue?.step }} of {{ STOP_STEPS.length }}</p>
          <Transition name="step-change" mode="out-in">
            <p :key="stopStepIndex" class="stop-instruction">{{ currentCue?.instruction }}</p>
          </Transition>
          <p v-if="paused" class="stop-paused-note" role="status">{{ pauseNote }}</p>
          <p v-else class="stop-countdown">{{ currentCue?.secondsRemaining }} <span>seconds</span></p>
        </div>
        <p class="stop-pace-note">About 60 seconds at the suggested pace. You can move through the steps at your own pace.</p>
      </div>

      <p v-if="paused && activeSkillId === 'breathing'" class="pausepath-status pause-message" role="status">{{ pauseNote }}</p>
      <div class="exercise-controls">
        <button v-if="!paused" class="pausepath-button secondary-action" type="button" @click="pauseExercise()">Pause</button>
        <button v-else class="pausepath-button primary" type="button" @click="resumeExercise">Resume</button>
        <button
          v-if="activeSkillId === 'stop' && !paused"
          class="pausepath-button primary"
          type="button"
          @click="nextStopStep"
        >{{ stopStepIndex === STOP_STEPS.length - 1 ? 'Finish now' : 'Next step' }}</button>
      </div>
      <p class="exercise-duration-note">Active duration {{ formatDuration(activeElapsedMs) }}. Pauses and inactive-tab time are excluded.</p>
    </section>

    <section v-else-if="screen === 'complete'" class="completion-screen" aria-labelledby="completion-title">
      <div class="completion-mark" aria-hidden="true">{{ sessionStatus === 'completed' ? '✓' : '·' }}</div>
      <p class="section-kicker">{{ sessionStatus === 'completed' ? 'A moment completed' : 'A moment taken' }}</p>
      <h2 id="completion-title">{{ sessionStatus === 'completed' ? 'This activity is complete' : 'You left the activity' }}</h2>
      <p class="completion-copy">
        {{ sessionStatus === 'completed' ? 'You can save this session, repeat the exercise, or return to the activities.' : 'You can save this session, repeat it, or return to the activities.' }}
      </p>
      <p class="duration-chip">Active exercise duration <strong>{{ formatDuration(sessionDurationMs) }}</strong> <span>· pauses excluded</span></p>
      <div class="save-session-area">
        <button v-if="!sessionSaved" class="pausepath-button primary" type="button" :disabled="sessionSaving" @click="saveSession">
          {{ sessionSaving ? 'Saving session…' : 'Save this session to history' }}
        </button>
        <p v-if="sessionSaved" class="pausepath-status" role="status">{{ sessionNotice }}</p>
        <p v-if="sessionError" class="pausepath-error" role="alert">{{ sessionError }}</p>
      </div>
      <div class="pausepath-secondary-actions completion-actions">
        <button class="pausepath-button quiet-button" type="button" @click="beginExercise(activeSkillId)">Repeat this activity</button>
        <button class="pausepath-button quiet-button" type="button" @click="screen = 'home'">Return to activities</button>
        <button class="pausepath-button quiet-button" type="button" @click="openHistory">View history</button>
      </div>
    </section>

    <section v-else-if="screen === 'history'" class="history-screen" aria-labelledby="history-title">
      <div class="history-heading">
        <div>
          <p class="section-kicker">Saved on this device</p>
          <h2 id="history-title">Your history</h2>
          <p>Only items you explicitly chose to save appear here.</p>
        </div>
        <button
          v-if="sessions.length || conversations.length"
          class="pausepath-button delete-history-button"
          type="button"
          @click="deleteAllHistory"
        >Delete all saved history</button>
      </div>
      <p v-if="historyLoading" class="pausepath-status" role="status">Loading saved history…</p>
      <p v-if="historyError" class="pausepath-error" role="alert">{{ historyError }}</p>
      <p v-if="!historyLoading && !sessions.length && !conversations.length" class="pausepath-status empty-history">No saved PausePath history.</p>

      <div v-if="sessions.length" class="history-group">
        <h3>Practice sessions</h3>
        <article v-for="session in sessions" :key="session.session_id" class="history-item">
          <div class="history-item-main">
            <span class="history-icon" :class="session.skill_id" aria-hidden="true">{{ session.skill_id === 'breathing' ? '◌' : 'S' }}</span>
            <div>
              <strong>{{ session.skill_id === 'breathing' ? '4–6 Breathing' : 'STOP' }}</strong>
              <div class="history-meta">
                <span>{{ formatDate(session.finished_at) }}</span>
                <span>{{ formatDuration(session.duration_ms) }}</span>
                <span class="status-pill">{{ session.status === 'completed' ? 'Completed' : 'Stopped' }}</span>
              </div>
            </div>
          </div>
          <div class="history-item-actions">
            <button class="pausepath-button quiet-button compact-button" type="button" @click="beginExercise(session.skill_id)">Repeat</button>
            <button
              class="pausepath-button delete-history-button compact-button"
              type="button"
              :disabled="deletingId === session.session_id"
              @click="deleteSavedItem('session', session.session_id)"
            >{{ deletingId === session.session_id ? 'Deleting…' : 'Delete' }}</button>
          </div>
        </article>
      </div>

      <div v-if="conversations.length" class="history-group">
        <h3>Fictional AI conversations</h3>
        <article v-for="conversation in conversations" :key="conversation.thread_id" class="history-item conversation-item">
          <div class="history-item-main conversation-main">
            <span class="history-icon conversation-icon" aria-hidden="true">✧</span>
            <div class="conversation-copy">
              <strong>Optional suggestion: {{ conversation.skill_id === 'breathing' ? '4–6 breathing' : 'STOP' }}</strong>
              <p v-for="(message, index) in conversation.messages" :key="conversation.thread_id + '-' + index">
                <span>{{ message.role === 'user' ? 'Fictional scenario: ' : 'PausePath: ' }}</span>{{ message.content }}
              </p>
            </div>
          </div>
          <button
            class="pausepath-button delete-history-button compact-button"
            type="button"
            :disabled="deletingId === conversation.thread_id"
            @click="deleteSavedItem('conversation', conversation.thread_id)"
          >{{ deletingId === conversation.thread_id ? 'Deleting…' : 'Delete' }}</button>
        </article>
      </div>

      <button class="pausepath-button quiet-button" type="button" @click="screen = 'home'">Back to activities</button>
    </section>

    <section v-else-if="screen === 'crisis'" class="crisis-screen" aria-labelledby="crisis-title">
      <div class="crisis-card">
        <p class="section-kicker">Static information · available without the model</p>
        <h2 id="crisis-title">Crisis information</h2>
        <p class="crisis-lead">If you are in the United States and need crisis support, call or text 988.</p>
        <div class="crisis-actions">
          <a href="tel:988">Call 988</a>
          <a href="sms:988">Text 988</a>
          <a href="https://988lifeline.org/get-help/" target="_blank" rel="noopener noreferrer">988 Lifeline information</a>
        </div>
        <p>For an immediate emergency, <a href="tel:911">call 911</a>.</p>
        <p class="crisis-limit">
          PausePath does not monitor users, assess risk, or provide crisis or emergency assistance.
          This limited phrase check can miss or overflag language and cannot determine anyone’s risk.
        </p>
        <p v-if="returnScreen === 'exercise'" class="pausepath-status" role="status">Your exercise is paused. Resume it only if you choose.</p>
        <button class="pausepath-button primary" type="button" @click="closeCrisisInformation">
          {{ returnScreen === 'exercise' ? 'Return to paused activity' : 'Back to PausePath' }}
        </button>
      </div>
    </section>

    <footer class="pausepath-footer">
      Fictional coursework prototype only · No clinical assessment or emergency monitoring
    </footer>
  </main>
</template>

<style scoped>
.pausepath-page {
  width: min(1080px, calc(100% - 40px));
  min-height: calc(100vh - 78px);
  margin: 0 auto;
  padding: 12px 0 54px;
  color: #253431;
  line-height: 1.55;
}
.pausepath-header {
  position: sticky;
  top: 0;
  z-index: 5;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  margin: 0 -20px;
  border-bottom: 1px solid rgba(204, 211, 199, .8);
  padding: 13px 20px 14px;
  background: rgba(247, 246, 240, .97);
  backdrop-filter: blur(12px);
}
.brand-block { min-width: 0; }
.brand-lockup { display: flex; align-items: center; gap: 11px; }
.brand-mark {
  display: grid;
  width: 40px;
  height: 40px;
  place-items: center;
  border: 1px solid #c9d9cc;
  border-radius: 14px;
  background: linear-gradient(145deg, #e9f0e7, #e9e5f2);
}
.brand-mark span {
  width: 17px;
  height: 17px;
  border: 2px solid #59776a;
  border-radius: 50% 50% 50% 10%;
  transform: rotate(-38deg);
}
.pausepath-header h1 {
  margin: 0;
  color: #253b35;
  font-family: Georgia, "Times New Roman", serif;
  font-size: 1.55rem;
  font-weight: 600;
  letter-spacing: -.035em;
  line-height: 1.1;
}
.pausepath-eyebrow, .section-kicker {
  margin: 0 0 4px;
  color: #586f5e;
  font-size: .72rem;
  font-weight: 750;
  letter-spacing: .09em;
  line-height: 1.35;
  text-transform: uppercase;
}
.pausepath-disclaimer {
  max-width: 560px;
  margin: 8px 0 0;
  color: #596761;
  font-size: .78rem;
  line-height: 1.4;
}
.pausepath-persistent-controls {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: 8px;
}
.pausepath-button {
  display: inline-flex;
  min-height: 46px;
  align-items: center;
  justify-content: center;
  gap: 8px;
  border: 1px solid #c9d2c8;
  border-radius: 13px;
  padding: 10px 16px;
  background: #fffefa;
  color: #304b40;
  font: inherit;
  font-size: .92rem;
  font-weight: 680;
  line-height: 1.2;
  text-align: center;
  text-decoration: none;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease, box-shadow 150ms ease, transform 150ms ease;
}
.pausepath-button:hover:not(:disabled) {
  border-color: #9db4a2;
  background: #f0f4ed;
  transform: translateY(-1px);
}
.pausepath-button:focus-visible, .scenario-form textarea:focus-visible,
.scenario-form input:focus-visible, .crisis-actions a:focus-visible,
.crisis-card a:focus-visible {
  outline: 3px solid #758fbd;
  outline-offset: 3px;
}
.pausepath-button:disabled { cursor: not-allowed; opacity: .58; }
.primary, .simpler-button[aria-pressed="true"] {
  border-color: #526f61;
  background: #526f61;
  color: #fff;
}
.primary:hover:not(:disabled) { border-color: #405c4e; background: #405c4e; }
.crisis-button { border-color: #c99084; background: #fff4ef; color: #713d37; }
.crisis-button:hover:not(:disabled) { border-color: #a96e63; background: #f9e9e3; }
.button-symbol { font-size: 1.2rem; line-height: .8; }
.leave-button { border-color: #8a9891; background: #f4f2ec; color: #35443e; }
.pausepath-safety-note {
  margin: 13px 0 30px;
  border: 1px solid #d6dfd4;
  border-left: 4px solid #728c76;
  border-radius: 0 12px 12px 0;
  padding: 10px 14px;
  background: #edf2e9;
  color: #43584b;
  font-size: .9rem;
  font-weight: 560;
}
.welcome-hero { max-width: 730px; margin: 0 auto 26px; text-align: center; }
.welcome-hero .section-kicker { margin-bottom: 9px; }
.welcome-hero h2, .exercise-heading h2, .completion-screen h2,
.history-heading h2, .crisis-card h2 {
  margin: 0;
  color: #293d35;
  font-family: Georgia, "Times New Roman", serif;
  font-size: clamp(2rem, 4.3vw, 3.15rem);
  font-weight: 500;
  letter-spacing: -.04em;
  line-height: 1.12;
}
.welcome-hero > p:last-child { max-width: 610px; margin: 13px auto 0; color: #5e6c65; font-size: 1.05rem; }
.skill-options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; }
.skill-choice {
  display: flex;
  min-height: 335px;
  flex-direction: column;
  align-items: flex-start;
  border: 1px solid #dce2d8;
  border-radius: 22px;
  padding: 22px 24px 24px;
  background: #fffefa;
  box-shadow: 0 12px 30px rgba(42, 58, 47, .045);
  transition: border-color 180ms ease, box-shadow 180ms ease, transform 180ms ease;
}
.skill-choice:hover { border-color: #c2d1c3; box-shadow: 0 16px 34px rgba(42, 58, 47, .075); transform: translateY(-2px); }
.stop-choice { background: linear-gradient(145deg, #fffefa 15%, #f8f6fc 100%); }
.skill-card-topline { display: flex; width: 100%; align-items: center; justify-content: space-between; }
.skill-duration {
  border: 1px solid #dbe4d9;
  border-radius: 999px;
  padding: 5px 10px;
  background: #f1f5ed;
  color: #536b5b;
  font-size: .78rem;
  font-weight: 700;
}
.stop-choice .skill-duration { border-color: #e1dced; background: #f2eff8; color: #625877; }
.skill-number { color: #68746a; font-size: .76rem; font-weight: 700; letter-spacing: .08em; }
.skill-art { position: relative; display: grid; width: 92px; height: 92px; place-items: center; align-self: center; margin: 17px 0 12px; }
.breathing-art-ring {
  position: absolute; width: 88px; height: 88px; border: 1px solid #cad9c9;
  border-radius: 50%; background: radial-gradient(circle, rgba(230,239,225,.42) 0 43%, transparent 44%);
}
.breathing-art-core {
  width: 45px; height: 45px; border: 1px solid #b3c8b4; border-radius: 50%;
  background: radial-gradient(circle at 35% 30%, #f9fbf5, #d5e4d5 75%);
  box-shadow: 0 6px 16px rgba(92,124,100,.12);
}
.stop-art { display: flex; gap: 8px; }
.stop-art-dot { width: 13px; height: 13px; border: 1px solid #c9bfdc; border-radius: 50%; background: #e8e2f0; }
.stop-art-dot:nth-child(2) { margin-top: 13px; background: #e0d9ec; }
.stop-art-dot:nth-child(3) { margin-top: -11px; background: #d9d1e7; }
.stop-art-dot:nth-child(4) { margin-top: 2px; background: #d0c7e2; }
.skill-copy { width: 100%; }
.skill-copy .section-kicker { margin-bottom: 4px; }
.skill-copy h3 {
  margin: 0; color: #2b4037; font-family: Georgia, "Times New Roman", serif;
  font-size: 1.55rem; font-weight: 500; letter-spacing: -.025em;
}
.skill-copy p:last-child { max-width: 420px; margin: 7px 0 18px; color: #626e66; line-height: 1.5; }
.skill-start { width: 100%; justify-content: space-between; margin-top: auto; }
.home-utility-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin: 16px 2px 36px; }
.home-utility-row > p { margin: 0; color: #68746c; font-size: .88rem; }
.personalized-context strong { color: #395443; }
.pausepath-secondary-actions { display: flex; flex-wrap: wrap; gap: 9px; }
.quiet-button { background: transparent; }
.choose-help {
  max-width: 850px; margin: 0 auto; border: 1px solid #ddd7e9; border-radius: 20px;
  padding: 24px; background: linear-gradient(135deg, #f6f3fa 0%, #fbfaf7 75%);
}
.ai-section-heading { display: flex; align-items: center; gap: 12px; }
.ai-orbit { display: grid; width: 38px; height: 38px; place-items: center; border: 1px solid #d6cde7; border-radius: 50%; background: #efebf6; }
.ai-orbit span { width: 12px; height: 12px; border: 2px solid #766b91; border-radius: 50%; }
.ai-section-heading h3 { margin: 0; color: #3c3a4d; font-family: Georgia, "Times New Roman", serif; font-size: 1.45rem; font-weight: 500; }
.optional-label { margin-left: auto; border: 1px solid #ddd6e9; border-radius: 999px; padding: 4px 10px; background: #f0edf6; color: #625977; font-size: .75rem; font-weight: 700; }
.ai-intro { margin: 13px 0 17px; color: #62616c; }
.scenario-form { display: grid; gap: 9px; }
.scenario-form > label:first-child { color: #3d4540; font-size: .9rem; font-weight: 700; }
.scenario-form textarea {
  width: 100%; min-height: 90px; resize: vertical; border: 1px solid #cfcbd8; border-radius: 13px;
  padding: 13px 14px; background: rgba(255,255,255,.86); color: #2d3732; font: inherit; line-height: 1.5;
}
.scenario-form textarea::placeholder { color: #73727b; }
.scenario-form textarea:disabled { background: #efedf2; }
.form-hints { display: grid; gap: 4px; }
.form-hints small { color: #62626c; font-size: .78rem; line-height: 1.45; }
.consent-option { display: flex; align-items: flex-start; gap: 9px; margin: 5px 0; color: #505653; font-size: .88rem; line-height: 1.45; }
.consent-option input { width: 18px; height: 18px; flex: 0 0 auto; margin: 1px 0 0; accent-color: #617d6c; }
.personalization-note { margin: -5px 0 4px 27px; color: #62626c; font-size: .78rem; line-height: 1.45; }
.ai-form-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
.quiet-note { color: #62645f; font-size: .82rem; }
.loading-spinner {
  width: 15px; height: 15px; border: 2px solid rgba(255,255,255,.48); border-top-color: #fff;
  border-radius: 50%; animation: pausepath-spin .8s linear infinite;
}
@keyframes pausepath-spin { to { transform: rotate(360deg); } }
.suggestion-result {
  display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-top: 18px;
  border: 1px solid #d4dfd2; border-radius: 15px; padding: 17px; background: #fffefa;
}
.suggestion-result h4 { margin: 2px 0 3px; color: #2d4037; font-family: Georgia, "Times New Roman", serif; font-size: 1.35rem; font-weight: 500; }
.suggestion-result p:last-child { margin: 0; color: #626d65; font-size: .9rem; }
.pausepath-status, .pausepath-error {
  margin: 14px 0 0; border: 1px solid #cedccd; border-radius: 12px; padding: 12px 14px;
  background: #f0f5ed; color: #43574a; line-height: 1.5;
}
.loading-status { display: flex; align-items: center; gap: 9px; }
.pausepath-error { border-color: #e0c1b9; background: #fbf0ec; color: #713d37; }
.exercise-screen, .completion-screen, .history-screen, .crisis-screen { max-width: 850px; margin: 0 auto; }
.exercise-heading { margin: 16px 0 4px; text-align: center; }
.exercise-heading .section-kicker { margin-bottom: 6px; }
.exercise-heading h2 { font-size: clamp(2rem, 4vw, 2.65rem); }
.exercise-heading > p:last-child { margin: 9px auto 0; color: #657169; }
.breathing-experience { display: flex; flex-direction: column; align-items: center; padding: 18px 0 2px; }
.breathing-orb {
  display: grid; width: clamp(230px, 48vw, 320px); aspect-ratio: 1; place-items: center;
  border: 1px solid #c8d8c8; border-radius: 50%;
  background: radial-gradient(circle at 38% 29%, rgba(255,255,255,.95), transparent 43%), radial-gradient(circle at 50% 58%, #dcebdc, #d2e2d6 72%, #cbdccd);
  box-shadow: 0 24px 58px rgba(83,114,91,.15), inset 0 0 0 13px rgba(255,255,255,.2);
  transform: scale(var(--breath-scale, .94)); transition: transform 130ms linear;
}
.breathing-orb-content { display: grid; min-width: 130px; justify-items: center; border-radius: 50%; padding: 18px; color: #355244; }
.breathing-phase { font-family: Georgia, "Times New Roman", serif; font-size: 1.75rem; font-weight: 500; text-transform: capitalize; }
.breathing-countdown { margin-top: 0; font-size: 3.35rem; font-weight: 500; line-height: 1.05; }
.breathing-caption { margin-top: 3px; color: #5d7564; font-size: .78rem; letter-spacing: .04em; }
.cycle-progress { display: flex; width: min(300px, 80%); align-items: center; justify-content: space-between; gap: 12px; margin: 23px 0 0; }
.cycle-dot { width: 14px; height: 14px; border: 1px solid #b8c7b9; border-radius: 50%; background: #fffefa; }
.cycle-dot.complete { border-color: #66816a; background: #66816a; }
.cycle-dot.current { box-shadow: 0 0 0 4px #e2ebe0; }
.cycle-label { margin: 9px 0 0; color: #66746b; font-size: .87rem; }
.cycle-label span { margin: 0 4px; color: #788178; }
.breathing-cue-text { min-height: 1.7em; margin: 12px 0 0; color: #3e5748; font-family: Georgia, "Times New Roman", serif; font-size: 1.24rem; text-align: center; }
.stop-experience { max-width: 680px; margin: 28px auto 0; }
.stop-step-list { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 0 0 20px; padding: 0; list-style: none; }
.stop-step-list li { display: flex; min-width: 0; align-items: center; gap: 8px; color: #656963; font-size: .82rem; }
.stop-step-list li > span:first-child { display: grid; width: 29px; height: 29px; flex: 0 0 auto; place-items: center; border: 1px solid #d3cfdb; border-radius: 50%; background: #f3f0f7; color: #655b7a; font-size: .78rem; font-weight: 700; }
.stop-step-list li.complete > span:first-child { border-color: #8da58e; background: #e7eee4; color: #48624e; }
.stop-step-list li.current { color: #49445a; font-weight: 700; }
.stop-step-list li.current > span:first-child { border-color: #84779f; background: #eae5f2; box-shadow: 0 0 0 4px #f2eff7; }
.stop-step-name { overflow: hidden; text-overflow: ellipsis; }
.stop-instruction-card { min-height: 245px; display: flex; flex-direction: column; align-items: center; justify-content: center; border: 1px solid #ddd8e8; border-radius: 22px; padding: 28px; background: linear-gradient(145deg, #fffefa, #f5f2fa); box-shadow: 0 14px 35px rgba(63,55,80,.065); text-align: center; }
.stop-instruction-card .section-kicker { color: #716887; }
.stop-instruction { max-width: 550px; margin: 9px 0 4px; color: #343544; font-family: Georgia, "Times New Roman", serif; font-size: clamp(1.65rem, 4.5vw, 2.45rem); font-weight: 500; letter-spacing: -.025em; line-height: 1.24; }
.stop-countdown { margin: 9px 0 0; color: #6b6280; font-size: 1rem; font-weight: 700; }
.stop-countdown span { font-size: .8rem; font-weight: 500; }
.stop-paused-note { margin: 10px 0 0; color: #625a76; }
.stop-pace-note { margin: 13px 0 0; color: #626760; font-size: .87rem; text-align: center; }
.step-change-enter-active, .step-change-leave-active { transition: opacity 140ms ease, transform 140ms ease; }
.step-change-enter-from { opacity: 0; transform: translateY(5px); }
.step-change-leave-to { opacity: 0; transform: translateY(-5px); }
.pausepath-status.pause-message { max-width: 600px; margin: 16px auto 0; }
.exercise-controls { display: flex; justify-content: center; flex-wrap: wrap; gap: 10px; margin: 21px 0 0; }
.exercise-controls .pausepath-button { min-width: 138px; }
.secondary-action { background: #fffefa; }
.exercise-duration-note { margin: 16px 0 0; color: #626961; font-size: .8rem; text-align: center; }
.completion-screen { padding: 34px 12px 12px; text-align: center; }
.completion-mark { display: grid; width: 58px; height: 58px; place-items: center; margin: 0 auto 17px; border: 1px solid #c9d9c8; border-radius: 50%; background: #ebf2e8; color: #526e57; font-size: 1.7rem; }
.completion-screen h2 { font-size: clamp(2rem, 4vw, 2.8rem); }
.completion-copy { max-width: 520px; margin: 12px auto; color: #66726a; }
.duration-chip { display: inline-flex; flex-wrap: wrap; justify-content: center; gap: 5px; margin: 10px auto 18px; border: 1px solid #d9e2d5; border-radius: 999px; padding: 9px 14px; background: #f0f4ed; color: #526458; font-size: .86rem; }
.duration-chip strong { color: #314c3b; }
.duration-chip span { color: #606e64; }
.save-session-area { min-height: 54px; }
.save-session-area .pausepath-status, .save-session-area .pausepath-error { width: fit-content; margin: 8px auto; }
.completion-actions { justify-content: center; margin-top: 17px; }
.history-screen { padding: 15px 0 8px; }
.history-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; margin-bottom: 19px; }
.history-heading h2 { font-size: clamp(2rem, 4vw, 2.7rem); }
.history-heading > div > p:last-child { margin: 8px 0 0; color: #606b63; }
.history-group { margin: 23px 0; }
.history-group h3 { margin: 0 0 9px; color: #59675e; font-size: .88rem; font-weight: 720; letter-spacing: .04em; }
.history-item { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin: 9px 0; border: 1px solid #dfe4dc; border-radius: 16px; padding: 15px 16px; background: #fffefa; box-shadow: 0 5px 15px rgba(42,58,47,.035); }
.history-item-main { display: flex; min-width: 0; align-items: flex-start; gap: 12px; }
.history-icon { display: grid; width: 38px; height: 38px; flex: 0 0 auto; place-items: center; border-radius: 13px; background: #eaf0e7; color: #59745f; font-size: 1.35rem; }
.history-icon.stop { background: #efebf5; color: #6d6283; font-family: Georgia, "Times New Roman", serif; }
.history-icon.conversation-icon { background: #f1edf7; color: #786b93; }
.history-item strong { color: #32463a; }
.history-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 13px; margin-top: 5px; color: #606b63; font-size: .82rem; }
.status-pill { border-radius: 999px; padding: 3px 8px; background: #edf2ea; color: #506450; font-size: .73rem; font-weight: 700; }
.history-item-actions { display: flex; flex: 0 0 auto; gap: 8px; }
.compact-button { min-height: 40px; padding: 8px 13px; font-size: .85rem; }
.delete-history-button { border-color: #dfc7c1; color: #75443d; }
.delete-history-button:hover:not(:disabled) { border-color: #c79b91; background: #fbefeb; }
.conversation-item { align-items: flex-start; }
.conversation-copy { min-width: 0; }
.conversation-copy p { margin: 5px 0 0; color: #626c64; font-size: .88rem; line-height: 1.5; overflow-wrap: anywhere; }
.empty-history { margin: 20px 0; }
.crisis-screen { padding: 4px 0 12px; }
.crisis-card { border: 1px solid #dfc8bf; border-radius: 20px; padding: clamp(22px, 5vw, 36px); background: #fffaf6; box-shadow: 0 12px 30px rgba(75,48,37,.06); }
.crisis-card .section-kicker { color: #87564a; }
.crisis-card h2 { font-size: clamp(2rem, 4vw, 2.7rem); }
.crisis-lead { margin: 15px 0 17px; color: #463d39; font-size: 1.1rem; font-weight: 600; }
.crisis-actions { display: flex; flex-wrap: wrap; gap: 10px; margin: 0 0 18px; }
.crisis-actions a { display: inline-flex; min-height: 46px; align-items: center; border: 1px solid #d8bbb0; border-radius: 12px; padding: 10px 15px; background: #fff; color: #75463d; font-weight: 720; text-decoration: none; }
.crisis-actions a:hover { background: #f9eee8; }
.crisis-card > p { color: #514944; line-height: 1.6; }
.crisis-card > p a { color: #70453b; font-weight: 700; }
.crisis-limit { margin: 18px 0; border-left: 4px solid #b78071; padding: 11px 14px; background: #f7eee8; color: #604841; }
.pausepath-footer { margin-top: 42px; color: #646d65; font-size: .77rem; text-align: center; }
.simpler-view .skill-choice, .simpler-view .choose-help, .simpler-view .history-item,
.simpler-view .stop-instruction-card, .simpler-view .crisis-card { box-shadow: none; border-width: 2px; }
.simpler-view .pausepath-button { min-height: 50px; font-size: 1rem; }
.simpler-view .breathing-orb { transform: scale(.94); transition: none; }
.simpler-view .stop-instruction { font-size: clamp(1.8rem, 5vw, 2.6rem); }
@media (max-width: 760px) {
  .pausepath-page { width: min(calc(100% - 28px), 620px); padding-top: 5px; }
  .pausepath-header { align-items: flex-start; flex-direction: column; gap: 12px; margin-right: -14px; margin-left: -14px; padding: 12px 14px; }
  .pausepath-persistent-controls { width: 100%; justify-content: flex-start; }
  .pausepath-persistent-controls .pausepath-button { flex: 1 1 auto; }
  .pausepath-disclaimer { max-width: 100%; }
  .pausepath-safety-note { margin: 10px 0 24px; }
  .skill-options { grid-template-columns: 1fr; }
  .skill-choice { min-height: 300px; }
  .home-utility-row { align-items: flex-start; flex-direction: column; margin-bottom: 27px; }
  .choose-help { padding: 20px; }
  .suggestion-result { align-items: flex-start; flex-direction: column; }
  .history-heading { flex-direction: column; }
}
@media (max-width: 480px) {
  .pausepath-page { width: calc(100% - 24px); }
  .pausepath-persistent-controls { display: grid; grid-template-columns: 1fr 1fr; }
  .crisis-button { grid-column: 1 / -1; }
  .pausepath-persistent-controls .pausepath-button { width: 100%; padding: 9px 10px; font-size: .83rem; }
  .welcome-hero { margin-bottom: 20px; }
  .welcome-hero h2 { font-size: 2.1rem; }
  .skill-choice { padding: 19px; }
  .choose-help { padding: 17px; }
  .ai-form-actions { align-items: stretch; flex-direction: column; }
  .ai-form-actions .pausepath-button { width: 100%; }
  .stop-step-list { gap: 3px; }
  .stop-step-list li { flex-direction: column; gap: 4px; font-size: .68rem; text-align: center; }
  .stop-step-list li > span:first-child { width: 27px; height: 27px; }
  .stop-step-name { max-width: 100%; }
  .stop-instruction-card { min-height: 225px; padding: 20px 14px; }
  .history-item { align-items: stretch; flex-direction: column; }
  .history-item-actions { width: 100%; }
  .history-item-actions .pausepath-button { flex: 1; }
  .completion-actions { flex-direction: column; }
  .completion-actions .pausepath-button { width: 100%; }
}
@media (prefers-reduced-motion: reduce) {
  .pausepath-page *, .pausepath-page *::before, .pausepath-page *::after {
    scroll-behavior: auto !important;
    transition-duration: .01ms !important;
    animation-duration: .01ms !important;
    animation-iteration-count: 1 !important;
  }
  .breathing-orb, .simpler-view .breathing-orb { transform: scale(.94) !important; transition: none !important; }
  .skill-choice:hover, .pausepath-button:hover:not(:disabled) { transform: none; }
}
</style>
