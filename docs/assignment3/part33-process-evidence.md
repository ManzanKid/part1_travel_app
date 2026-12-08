# Assignment 3.3 — Process Evidence

**Date:** December 7, 2026  
**Branch:** `assignment3-part3`

## Real testing issue: npm's Node wrapper failed at startup

### What went wrong

Running the documented frontend command `npm test` did not start the test runner. The installed Anaconda Node runtime could not resolve a SQLite symbol required by `libnode`.

### How it was discovered and evidence

The failure occurred when `npm test` was run from `frontend/`:

```text
exit code: 134
dyld[34171]: Symbol not found: _sqlite3changeset_apply
  Referenced from: /opt/anaconda3/lib/libnode.147.dylib
  Expected in: /opt/anaconda3/lib/libsqlite3.3.53.2.dylib
```

This happened before any frontend test executed. It is a local Node/SQLite dynamic-library startup problem, not a failed application assertion.

### What changed to address it

No application code, package, or installed file was changed for this issue. I used the already installed Node executable directly and preloaded the sibling SQLite library documented for this workspace:

```bash
env DYLD_INSERT_LIBRARIES=/opt/anaconda3/lib/libsqlite3.3.53.4.dylib DYLD_FORCE_FLAT_NAMESPACE=1 \
  /opt/anaconda3/bin/node --test tests/pausepathRules.test.mjs
```

The production build was run through the installed Vite CLI with the same temporary environment override and wrote output under `/private/tmp`.

### Did the correction work?

Yes for verification through direct Node: the frontend suite passed **5 tests, 0 failures**, and the production build passed with **21 modules transformed**. The standard `npm test` wrapper remains unable to start on this host. Vite also printed its existing config-loader warning about ESM syntax in `vite.config.js`; the build still completed successfully.

## Small code example for the demonstration

In `frontend/src/components/PausePath.vue`, the `breathingVisualStyle` computed value uses the existing exercise elapsed time to derive the circle scale:

```js
const cyclePosition = activeElapsedMs.value % BREATHING_CYCLE_MS
const inhaleDuration = BREATHING_PHASES[0].durationMs
const isInhaling = cyclePosition < inhaleDuration
const phaseElapsed = isInhaling ? cyclePosition : cyclePosition - inhaleDuration
const phaseDuration = isInhaling ? inhaleDuration : BREATHING_PHASES[1].durationMs
const progress = phaseElapsed / phaseDuration
const scale = isInhaling ? 0.88 + progress * 0.18 : 1.06 - progress * 0.18
return { '--breath-scale': String(scale) }
```

The value is visual only: `activeElapsedMs` remains the timer source, and the computed style does not change timing, pause/resume behavior, or exercise steps. This is a compact example to explain in the demonstration.

## Other verification limits

No live OpenRouter calls were made. The browser connection service had no available browser in this agent session, so browser interactions and peer observations are still for the student to complete in `part33-evaluation.md`. The local frontend and backend were already running; the visual UI was not represented as browser-tested.
