# TrustIssues — Test-Gated Development Roadmap

Every phase below must pass its **Test Gate** (`python -m pytest -v` with zero failures) before moving to the next phase. This keeps the codebase playable, verifiable, and safe for parallel GitHub collaboration.

---

## Phase 1 — Core Engine Polish, Camera & Multi-Level Loop (`Status: Passed Gate — 13/13 Tests`)
**Goal:** Deliver crisp *Level Devil* game feel, scrolling maps, troll/sliding terrain, and multi-level progression.
- **Deliverables:**
  - Smooth `2D` scrolling camera clamped to level bounds (`SCREEN_WIDTH x SCREEN_HEIGHT` viewport over arbitrarily wide maps)
  - Jump corner-correction (`<= 6 px` ceiling edge nudge) alongside coyote time, jump buffering, and variable jump height
  - Sliding floor segments (`slide_dx` displacement after telegraph) + fake/hidden troll blocks (`fake_blocks`)
  - Multi-level campaign loader (`levels/level_*.json`) with level-clear transition & victory state
  - Starter campaign: `level_01_intro.json` + wider `level_02_shifting_halls.json`
- **Phase 1 Test Gate:**
  - All `tests/test_smoke.py` and `tests/test_phase1_engine.py` pass (`100%`)
  - Headless simulation runs cleanly on every level in `levels/`

---

## Phase 2 — Physics-Aware `A* + RRT` Fairness Coordinator & Smart Bot
**Goal:** Replace the structural stub in `FairnessCoordinator.verify_feasible_path` with genuine kinodynamic reachability verification and upgrade `BotPlayer` to follow real jump paths.
- **Deliverables:**
  - Jump-arc reachability graph + `A*` solver parameterized by `JUMP_VELOCITY`, `GRAVITY`, `MAX_RUN_SPEED`, and `COYOTE_TIME_SECONDS`
  - Continuous `RRT` fallback for dynamic moving-platform/door configurations
  - Spatial/temporal zone cooldown budget (anti-spam arbitration)
  - Smart `AStarBotPlayer` (optimal) and `NoisyBotPlayer` (human-like reaction delay + jump jitter)
- **Phase 2 Test Gate:**
  - `FairnessCoordinator` rejects mutations that seal the level or create unjumpable pits (`100%` catch rate on adversarial test maps)
  - `AStarBotPlayer` solves static `level_01` and `level_02` headlessly
  - Coordinator verification latency benchmark stays within `< 3 ms` per decision cycle on average

---

## Phase 3 — Full AI Agent Implementations (All 4 Adversaries)
**Goal:** Upgrade all 4 agents from baseline hooks to their complete CS-272 AI algorithms.
- **Deliverables:**
  1. **Spike Traps (`ThompsonSamplingSpikeAgent`):** Wire real attempt/escape/death outcome feedback (`record_outcome`) + contextual velocity/distance arms + regret tracking
  2. **Moving Platforms & Saws (`KalmanFuzzyPlatformAgent`):** Full matrix `2D` Kalman Filter (`numpy`) + multi-input Fuzzy Inference System (landing error, vertical gap, jump commitment)
  3. **Stair Manipulators & Baiting Door (`MCTSStairAgent`):** Real UCT tree search (`N` iterations, rollouts scored by path-length inflation via Phase 2 `A*`)
  4. **Manipulator Walls & Collapsible Floors (`GeneticWallAgent`):** Offline GA trainer script (`scripts/train_ga.py`) evolving genomes against `BotPlayer` + saving best policies to JSON
- **Phase 3 Test Gate:**
  - Unit tests verify Kalman prediction RMSE bounds, Fuzzy output monotonicity, Thompson Sampling posterior convergence over simulated trials, MCTS UCT exploration/exploitation, and GA fitness improvement across generations

---

## Phase 4 — Live AI Debug HUD, Director Pacing & Full Integration
**Goal:** Connect all 4 agents + Coordinator + visual AI introspection cleanly for demos and playtesting.
- **Deliverables:**
  - Toggleable `[F1]` AI Debug Overlay rendering live `A*`/`RRT` feasible path, Kalman predicted landing trajectory, Thompson Sampling arm probabilities, and MCTS candidate scores
  - Director pacing layer preventing unfair overlapping trap bursts across adjacent zones
  - Pause/Level-Select menu and clean victory screen
- **Phase 4 Test Gate:**
  - End-to-end integration test running all 4 agents simultaneously through `FairnessCoordinator` over multi-attempt bot sessions with `0` unsolvable states

---

## Phase 5 — Campaign Expansion, Experiments & CS-272 Evaluation
**Goal:** Produce final levels, automated benchmark plots (`matplotlib`), and submission-ready experimental data.
- **Deliverables:**
  - Progressive campaign (`Levels 01–04` scaling from 1-agent focus to full 4-agent coordination)
  - Evaluation runner (`scripts/evaluate.py`) exporting plots: Static vs. Adaptive death/clear rates, Thompson Sampling regret curve, Kalman RMSE, and frame-time profile
- **Phase 5 Test Gate:**
  - Full `pytest` suite passes across all levels + reproducible benchmark script generates all evaluation plots cleanly
