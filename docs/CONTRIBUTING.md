# Contributing Guide

Welcome! This project is organized so multiple collaborators can work in parallel on the game engine, AI agents, Fairness Coordinator, and levels without merge conflicts.

---

## 1. Local Setup (Windows / macOS / Linux)

Requires **Python 3.12+** (tested on Python 3.14).

```powershell
# Clone repository and enter folder
git clone https://github.com/Sanan507/trust-issues-ai.git
cd trust-issues-ai

# Install dependencies (or use a virtual environment)
python -m pip install -r requirements.txt
python -m pip install -e .
```

> **Windows tip:** If `pytest` is not on your `PATH`, always run `python -m pytest -v`.

---

## 2. Running & Testing

```powershell
# Run all automated tests
python -m pytest -v

# Run headless bot simulation (no display needed)
python -m ai2dgame.main --headless

# Play interactively (Arrow keys / WASD + Space, F1 toggles AI debug HUD, R resets)
python -m ai2dgame.main
```

---

## 3. Parallel Collaboration Workflow

To avoid stepping on each other's work:
- **Engine / UI (`src/ai2dgame/engine/`, `src/ai2dgame/ui/`):** Physics, entity lifecycles, level schema, rendering, and audio. Never import AI agent internals here.
- **Coordinator & Bots (`src/ai2dgame/coordinator/`, `src/ai2dgame/bots/`):** Fairness Contract, Physics-Aware A\* + RRT reachability verifier, and evaluation bots.
- **AI Agents (`src/ai2dgame/agents/`):** Each agent lives in its own module (`wall_ga.py`, `spike_ts.py`, `platform_kf_fuzzy.py`, `stair_mcts.py`).
- **Levels (`levels/`):** Self-contained JSON files validated by Pydantic on load.

### Branch & PR Rules
1. Create feature branches: `feat/<area>-<short-name>` (e.g., `feat/coordinator-astar`, `feat/level-03`).
2. Follow the test gates in [docs/ROADMAP.md](./ROADMAP.md) before starting the next phase.
3. Add or update unit tests in `tests/` for every physics, coordinator, or agent change.
4. Ensure `python -m pytest -v` passes with `0` failures before opening or merging a Pull Request.
