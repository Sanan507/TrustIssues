# Trust-Issues

A 2D adaptive-trap platformer for **CS-272 (Artificial Intelligence)** written in pure Python using **pygame-ce**. Three scheming trap agents coordinate collapsible floors, sliding walls, retractable spikes, adaptive moving platforms, and dynamic stairs in response to player behavior across 5 stages while mathematically verifying that every stage remains solvable.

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

# Jump straight to a specific stage (1..5) with the Bot Player enabled
python -m trust_issues --level 5 --bot

# Run a headless bot simulation (no window)
python -m trust_issues --headless --level 1 --ticks 240

# Run tests and linter
python -m pytest -v
python -m ruff check src tests
```

## Controls

- **Move:** `A` / `D` or `Left` / `Right`
- **Jump:** `Space` / `W` / `Up` (variable height; coyote time & jump buffer)
- **Quick Dash:** `Shift` / `K` / `X`
- **Retry Stage:** `R`
- **Pause:** `Esc` / `P`
- **Toggle AI Debug View:** `F3` / `Tab`
- **Toggle Autonomous Bot:** `B`

## Adaptive AI Architecture

- **Trajectory Prediction (`PlayerPredictor`):** Kalman-filtered position/velocity estimator projecting a 20-step 30 Hz physics jump arc and landing reticle.
- **Spike Traps (`AdaptiveAIBrain` — Thompson Sampling):** Beta-posterior multi-armed bandit selecting timing/range arms across attempts.
- **Manipulator Walls (`AdaptiveAIBrain` — Genetic Algorithm):** Evolves wall range, telegraph scale, combo weight, and lead time genomes with elitism, crossover, and mutation.
- **Moving Platforms (`AdaptiveAIBrain` — Fuzzy Logic):** Smoothly shifts between `PATROL`, `CARRY`, `LURE-DRIFT`, and `DISRUPT-SLIDE` using Kalman landing proximity.
- **Stair Manipulators (`AdaptiveAIBrain` — MCTS):** UCB1 rollouts evaluating discrete stair layouts in real time.
- **Fairness Gate (`LevelSolvabilityChecker`):** A* jump-arc reachability verifier run after every placement and stair change (including inverted ceiling paths on Stage 5) so no trap ever softlocks a stage.

## Project Layout

- `src/trust_issues/` — Core game package (`ai/`, `entities/`, `ui/`, `director.py`, `game_state.py`, `app.py`)
- `levels/` — JSON stage definitions for Stages 1–5 (`level_1.json`–`level_5.json`)
- `assets/` — Sprites, backgrounds, TrueType fonts, and audio SFX/BGM
- `tests/` — Pytest unit and headless integration tests
