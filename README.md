# Trust-Issues

A 2D adaptive-trap platformer for **CS-272 (Artificial Intelligence)** written in pure Python using **pygame-ce**. Three scheming trap agents coordinate collapsible floors, sliding walls, retractable spikes, adaptive moving platforms, and dynamic stairs in response to player behavior across 6 stages with A* checks for candidate layouts.

> **Branch archive:** The earlier prototype is preserved on `legacy-python`.

## Setup

Requires Python 3.11+ (tested on Python 3.14).

```powershell
python -m pip install -r requirements.txt
# Optional editable install (or set PYTHONPATH=src):
python -m pip install -e ".[dev]"
```

## Run & Test

```powershell
# If not installed editably, point Python at src/:
$env:PYTHONPATH = "src"

# Play the game
python -m trust_issues

# Jump straight to a specific stage (1..6) with the Bot Player enabled
python -m trust_issues --level 6 --bot

# Run a headless bot simulation (no window)
python -m trust_issues --headless --level 1 --ticks 240

# Run tests and linter
python -m pytest -v
python -m ruff check src tests
```

## Experimental neural runner

Run these from the repo root with the game environment active. Training uses the CPU,
the existing physics engine and temporary in-memory saves. No GPU or ML package is required.

```powershell
$env:PYTHONPATH = "src"
python -m trust_issues --level 1 --hybrid
python -m trust_issues.train --evaluate-only --eval-runs 5 --eval-seed 20000
# Retrain and replace src/trust_issues/ai/runner.json
python -m trust_issues.train --runs 8 --epochs 40 --eval-runs 5
```

The optional hybrid uses a neural network to rank candidate moves on stages 1–3.
It still simulates collisions before acting. A change in trap warnings invalidates
queued moves, and the planner excludes crumbling floors from predicted landings.
Stages 4–6 use the original planner, as does the standard `--bot` option.
The planner has access to game state, including visible spike objects before activation.
There is no guarantee against hazards appearing after a jump.

The checkpoint learned by behavioral cloning from 501 decisions in successful
planner runs on stages 1–3 (seeds 0–7 per stage). Its 37 input features describe
movement, the portal, local geometry, spikes and moving or warning surfaces.
It has 20 tanh hidden units and seven action scores. Training uses cross-entropy
and stochastic gradient descent. The network-only evaluation holds movement for up
to nine ticks and rechecks alerts. Training never reads or writes player progress.

### First evaluation

Each entry counts first-attempt clears within 420 ticks at 60 Hz. Each controller
saw the same five seeds per stage (20000–20004), after development on 10000–10003.

| Controller | Stage 1 | Stage 2 | Stage 3 | Total |
| --- | --- | --- | --- | --- |
| Original planner | 5/5 | 5/5 | 5/5 | 15/15 |
| Network alone | 1/5 | 1/5 | 0/5 | 2/15 |
| Planner with warning handling | 4/5 | 5/5 | 5/5 | 14/15 |
| Hybrid | 5/5 | 5/5 | 5/5 | 15/15 |

This small sample shows no clear advantage over the original planner. Use new
evaluation seeds for further experiments. Each output pair reports success and ticks.

## Controls

- **Move:** `A` / `D` or `Left` / `Right`
- **Jump:** `Space` / `W` / `Up` (variable height; coyote time & jump buffer)
- **Quick Dash:** `Shift` / `K` / `X`
- **Retry Stage:** `R`
- **Pause:** `Esc` / `P`
- **Toggle AI Debug View:** `F3` / `Tab`
- **Toggle Autonomous Bot:** `B`

## Watch the agents decide

Start a stage, press **F3** (or **Tab**), then select **Agents**. Press **B** for the autonomous runner. Stage 4 has multiple switchbacks and is useful for observing placement changes.

- **Placement bids** show the most recent relocation proposals. Each available policy nominates one site. Holes favor familiar landing columns, spikes cover predicted landings, and walls respond to fast approaches. The director checks clearance and A* reachability before placing the winning trap.
- **Activation bids** show the latest eligible strategies and scores. Higher utility is preferred. Scores combine the current situation and recent outcomes, and are not probabilities. Green highlights the selected proposal. A held round means the gate blocked an action or placement is pending.
- **Team activity** shows the latest six decisions in simulation seconds. Agents can respond to a different agent in the same group within 1.25 seconds and 65–270 pixels. An assist must be linked to a specific activation to earn credit.
- **Stage memory** combines bot and human play on that stage. Jump, dash and landing counts, landing columns, and separate policy statistics persist at death or completion. Older saves start with empty team statistics. Temporary requests reset on respawn.

The activation auction gives at least 200 ms of warning and allows at most two winning bids per 650 ms. Decoys add 100 ms. Scripted switches, automatic pressure floors, permanent spikes, platform motion and stairs have independent rules. A* checks a layout approximation, not every possible timing or player's reaction. Recent hits give two points and linked assists give one. Wall and pit attribution use proximity estimates. This is a utility-based team with a shared message board and a central referee. No neural training is required.

## Adaptive AI Architecture

- **Bot Player (bounded best-first search):** Press `B` to let the bot play the current stage. It tests up to 1.5 seconds of movement using the explorer's physics, scores landings along the route, and follows the live exit. It treats visible spikes as hazards and moving surfaces as stationary during each forecast, so it can still miss a landing and retry. Press `B` again to take over.
- **Trajectory Prediction (`PlayerPredictor`):** Kalman-filtered position/velocity estimator projecting a 20-step 30 Hz physics jump arc and landing reticle.
- **Spike Traps (`AdaptiveAIBrain` — Thompson Sampling):** Beta-posterior multi-armed bandit selecting timing/range arms across attempts.
- **Manipulator Walls (`AdaptiveAIBrain` — Genetic Algorithm):** Evolves wall range, telegraph scale, combo weight, and lead time genomes with elitism, crossover, and mutation.
- **Moving Platforms (`AdaptiveAIBrain` — Fuzzy Logic):** Smoothly shifts between `PATROL`, `CARRY`, `LURE-DRIFT`, and `DISRUPT-SLIDE` using Kalman landing proximity.
- **Stair Manipulators (`AdaptiveAIBrain` — MCTS):** UCB1 rollouts evaluating discrete stair layouts in real time.
- **Fairness Gate (LevelSolvabilityChecker):** A* checks jump-arc reachability for proposed layouts and stair changes.

## Project Layout

- `src/trust_issues/` — Core game package (`ai/`, `entities/`, `ui/`, `director.py`, `game_state.py`, `app.py`)
- `levels/` — JSON stage definitions for Stages 1–6 (`level_1.json`–`level_6.json`)
- `assets/` — Sprites, backgrounds, TrueType fonts, and audio SFX/BGM
- `tests/` — Pytest unit and headless integration tests
