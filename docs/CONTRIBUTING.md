# Contributing

## 1. Local Setup

Requires Python 3.12 or newer (tested on Python 3.14).

```powershell
git clone https://github.com/Sanan507/trust-issues-ai.git
cd trust-issues-ai

python -m pip install -r requirements.txt
python -m pip install -e .
```

Windows note: if `pytest` is not on your `PATH`, run `python -m pytest -v`.

## 2. Common Commands

```powershell
# Run all tests
python -m pytest -v

# Run headless bot simulation
python -m ai2dgame.main --headless

# Launch interactive window
python -m ai2dgame.main
```

## 3. Code Ownership Boundaries

To reduce merge conflicts when working in parallel:
- Engine and UI (`src/ai2dgame/engine/`, `src/ai2dgame/ui/`): physics, level loading, rendering, and audio. Do not import AI agents here.
- Coordinator and Bots (`src/ai2dgame/coordinator/`, `src/ai2dgame/bots/`): fairness checks, reachability verification, and evaluation bots.
- AI Agents (`src/ai2dgame/agents/`): keep each agent self-contained in its own module.
- Levels (`levels/`): JSON maps validated by Pydantic on load.

## 4. Branch and Pull Request Rules

1. Use feature branches named `feat/<area>-<short-name>` (for example, `feat/ui-menus` or `feat/level-03`).
2. Follow the test gates in [ROADMAP.md](./ROADMAP.md) before starting the next phase.
3. Add or update unit tests in `tests/` for every behavior change.
4. Make sure `python -m pytest -v` and `python -m ai2dgame.main --headless` pass before opening a PR.
