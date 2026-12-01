# Project Rules for TrustIssues

1. Architectural boundaries:
   - Keep `src/ai2dgame/engine/`, `src/ai2dgame/agents/`, `src/ai2dgame/coordinator/`, `src/ai2dgame/bots/`, and `src/ai2dgame/session.py` free of `pygame` imports.
   - AI agents must only return `ActionProposal` lists from `propose(world, dt)` and update internal state via `on_events` or `on_attempt_end`. Never mutate `WorldState` directly inside an agent.
   - Use `WorldState.clone_for_planning()` for non-mutating reachability checks and tree rollouts.

2. Level design constraints:
   - Validate all levels in `levels/level_*.json` against `LevelSchema` (`load_level`).
   - Current jump envelope (`JUMP_VELOCITY = -560`, `GRAVITY = 1450`) gives ~`108 px` peak height and ~`208 px` flat jump span. Keep required gaps `<= 150 px` and step heights `<= 90 px`.
   - Never break existing entity IDs or counts in `level_01_intro.json` or `level_02_shifting_halls.json` without updating tests.

3. Documentation style:
   - Keep `README.md` in repo root and project guides in `docs/`.
   - Write plain, direct engineering prose in `.md` files with no em dashes or decorative icons.

4. Verification gate before completing any task:
   - Run `python -m ruff check src tests scripts`
   - Run `python -m pytest -v`
   - Run `python -m ai2dgame.main --headless`
