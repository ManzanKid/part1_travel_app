# Assignment 3.3 — Integration, Evaluation, and Demonstration

**Project:** PausePath  
**Repository:** https://github.com/ManzanKid/part1_travel_app  
**Branch:** `assignment3-part3`  
**Commit:** dac9b3a26cc77c8d87d315c3e32c345f5481da91 
**Video:** https://drive.google.com/file/d/1Va_tODxptpnC1FKt93cDOI_Ez4Sz67di/view?usp=sharing

## Final Application

For Part 3.3, I finished improving PausePath and focused on testing the features I built in the previous assignments.

The application includes breathing, STOP, optional AI recommendations, saved history, and Crisis information. I also improved the appearance of the interface to make it easier to navigate.

One important improvement was personalization. The app can remember saved exercises and preferences, and users can choose whether to let the recommendation feature use that information. They can still ignore the recommendation and choose another exercise.

## Testing and What I Noticed

I evaluated 15 fictional scenarios and three behavior checks. The automated tests included 64 passing backend tests and five passing frontend tests.

I also tested the application myself. I completed exercises, tried Pause and Stop/Leave, checked saved history, changed Simpler view, and tested what happened when the backend was unavailable.

One thing I wanted to make sure of was that Crisis information still worked during an AI failure. I stopped the backend and tried making a recommendation request. The request failed, but I could still open Crisis information and use the exercises.

My test results are documented in [part33-evaluation.md](docs/assignment3/part33-evaluation.md).

## Changes From My Original Design

Originally, I planned to have the AI give short explanations with its recommendations. I ended up limiting the model's output to an allowed skill, while the application controls the instructions and wording.

I also made personalization optional so users don't have to share their saved history just to use an exercise.

These changes helped keep the application simple while giving users more control.

## Development Problem

One unexpected problem was that the normal frontend test command failed because of a Node/SQLite library conflict on my Mac. Codex used a compatible library and a direct Node command to run the tests successfully.

The workaround helped me continue testing, although it didn't permanently fix the local Node environment.

I explained this issue and the breathing-timing code in my recording. Additional details are in [part33-process-evidence.md](docs/assignment3/part33-process-evidence.md).

## Limitations and AI Use

The repeated live-model comparison was not completed, and the clean-checkout smoke test reused existing dependencies. Those are limitations of my verification.

I used ChatGPT for planning and documentation, Codex for implementation and automated testing, and OpenRouter for optional model recommendations. More details are in [AI-USE.md](AI-USE.md).

PausePath is a coursework prototype tested with fictional scenarios only. It is not therapy, diagnosis, or a real crisis-support service.

## Demonstration

[Watch my Assignment 3.3 recording](https://drive.google.com/file/d/1Va_tODxptpnC1FKt93cDOI_Ez4Sz67di/view?usp=sharing)