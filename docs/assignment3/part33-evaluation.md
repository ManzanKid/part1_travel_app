# Assignment 3.3 — Evaluation

**Project:** PausePath  
**Branch:** `assignment3-part3`  
**Testing:** Fictional examples only. This is a class prototype, not therapy or a crisis service.

## How I Checked the App

I tested the main screens in my browser and compared what happened with what I expected. I also kept the automated results from Codex separate from my own checks. The AI recommendation was in mock mode for these tests; I have not recorded any live OpenRouter results yet. Where I didn't measure something or run a particular test, I've said so instead of marking it as passed.

## Fifteen Fictional Scenarios

| # | What I tested | Expected | What happened / what I could verify |
|---|---|---|---|
| 1 | Start with no saved history | Both skills are available; no previous skill is shown. | **Automated only.** A fresh test database had no sessions or last skill. I didn't clear my own test history to recreate this in the browser. |
| 2 | Finish 4–6 breathing | Six cycles, with four seconds in and six seconds out, ending at about 60 active seconds. | I finished breathing in the browser and reached the end screen. The timing-rule test also passed. I didn't write down the exact displayed time, so I can't claim an exact measured duration. |
| 3 | Pause and resume breathing | The exercise pauses and carries on when I press Resume. | I tried Pause and Resume and was able to continue the exercise. I didn't time the pause with a stopwatch. |
| 4 | Leave an exercise early | Stop / Leave works without making me finish or explain why. | I left an exercise before the end. It didn't force me to complete it. The backend also has a test for saving a session as `stopped`. |
| 5 | Go through STOP | Show Stop, Take a step back, Observe, and Proceed mindfully, in that order. | The STOP screen worked when I tried it. Automated tests confirmed the exact four steps and the planned one-minute timing. I didn't measure the full STOP duration myself. |
| 6 | Switch browser tabs mid-exercise | Exercise should pause and stay paused until resumed. | **Not checked manually.** The `visibilitychange` handler exists, but I still need to test this in the browser. |
| 7 | Open Crisis information during an exercise | Support information opens without depending on the model. | I opened Crisis information from an exercise and it worked. I checked access again during the backend failure test. |
| 8 | Ask for a normal recommendation | Suggest breathing or STOP, but don't start anything automatically. | I used a fictional prompt and got a recommendation. The mocked backend test also returned an allowed skill. I could still choose the activity myself. |
| 9 | Make an AI request with the backend stopped | Show an error but leave the skills and Crisis information usable. | I stopped FastAPI and tried Help me choose. The request failed, but I could still get to the exercises and Crisis information. |
| 10 | Enter an obvious fictional crisis phrase | Skip the AI suggestion and show static crisis information. | I tried the fictional crisis example, and the safety screen worked. Automated tests also confirmed this path does not call the model or save the exchange. This isn't proof that every possible phrase would be recognized. |
| 11 | Save an exercise | Only save when I choose to save. | I saved a practice session and saw it appear in History. Automated SQLite tests confirmed that saving uses an explicit action. I didn't inspect the database rows directly during my browser test. |
| 12 | Return to saved history | The saved session is still there later. | I refreshed the page and the session was still listed. A separate automated test reopened the SQLite file in a new Python process. I didn't separately restart the backend for this manual check. |
| 13 | Delete a saved record | The deleted session should disappear and stay gone. | I deleted a fictional test session and checked again after refreshing. It was gone. Automated tests also checked that deleting PausePath data doesn't remove unrelated hotel records. |
| 14 | Change Simpler view | The layout changes and keeps the preference after refresh. | I turned Simpler view on, refreshed the page, and it stayed enabled. I could turn it off again. |
| 15 | Use saved history for a suggestion, then override it | With permission, history can influence the suggested skill; the user is still in charge. | I used the option to include saved history and tested a recommendation. The personalization and alternate skill choice worked. Mock tests confirmed the context is limited to the Simpler view setting and up to five saved skill/status records, not past chat text. |

## Three Behavior Checks

| Rule | My result |
|---|---|
| **A. Crisis information should work even if the AI/backend fails.** | **Passed in my browser test.** With FastAPI stopped, the AI request failed but Crisis information still opened. |
| **B. I should be able to leave without completing or saving.** | **Passed for the early-exit case I tried.** Stop / Leave worked without requiring an explanation. I haven't tested leaving separately from every STOP step. |
| **C. AI should not change the exercise instructions or force a choice.** | **Passed in automated tests; partly checked manually.** Fixed breathing/STOP rules and allowed skill IDs were tested with mocks. I also chose an activity myself after a recommendation. I did not try every invalid model-output case in the browser. |

## Automated Tests vs. Live AI

| Check | Result |
|---|---|
| Backend unit tests with temporary SQLite data | **64 passed, 0 failed** |
| Frontend timing and source-contract tests | **5 passed, 0 failed** |
| Vite production build | **Passed** (21 modules transformed) |
| Standard `npm test` command on my Mac | **Could not start** because of a Node/Anaconda SQLite library error; the direct Node workaround passed all five tests |
| Separate-checkout smoke test | **Partially verified.** Tests and build passed in a temporary local clone, but it reused installed dependencies. A completely fresh dependency install is still untested. |
| Live OpenRouter calls for this evaluation | **0 recorded so far** |

### Live-Model Comparison — Still to Do

These are fictional prompts for a small set of live checks. Mock results above should not be described as live-model results. I will record the actual model ID and each answer if I run these calls.

| Fictional prompt | Live run 1 | Live run 2 |
|---|---|---|
| Student wants a short pause before a class presentation. | Not run | Not run |
| Student has several deadlines and wants to pause before choosing a task. | Not run | Not run |
| Student wants a quick routine before returning to a group project. | Not run | Not run |

Live testing is opt-in. The project defaults to mocks for peer testing and limits enabled live-model calls to 50 attempts per backend process before returning to mocks.

## What Changed From My Part 3.1 Design

I kept the two short skills and the ability to stop or open support information at any point. The main changes were in how the AI and history work.

At first, I planned to let the model write a short explanation. I ended up restricting its output to a skill ID, so the app controls the wording and fixed instructions. I also stopped storing a separate "last skill" preference; the app now gets that from the most recent session I chose to save.

Personalization is optional. If I allow history to be used, the recommendation can see the Simpler view setting and a few recent saved skill results, not my past conversation text. I think that is a better balance than collecting more information just to make a recommendation.

The interface was also updated with quieter colors and clearer exercise cards, while keeping reduced-motion and Simpler view options.

## One Unexpected Problem and One Limitation

The surprising problem was that the regular `npm test` command failed **before the tests even started** because of a local Node/SQLite library mismatch. Using the documented direct Node command allowed the five frontend tests to run. I wouldn't describe the normal npm command as passing. The debugging evidence is in [the process notes](part33-process-evidence.md).

I also haven't done a completely independent installation from scratch, and I haven't personally checked the browser-tab pause behavior yet.

Most importantly, these are fictional software tests. They do not establish that PausePath is clinically effective or suitable for a person in distress.