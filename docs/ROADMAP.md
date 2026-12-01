# Development Roadmap

Each phase has a test gate. All tests (`python -m pytest -v`) must pass before starting the next phase.

## Phase 1: Core Engine and Architecture Foundation (Completed - 16/16 tests)

Goal: Build the deterministic simulation loop, object-affordance models, and testing setup.

Deliverables:
- 60 Hz deterministic AABB physics (coyote time, jump buffer, variable jump height, corner correction).
- 2D scrolling camera clamped to level bounds.
- Pydantic-validated JSON level loader and multi-level campaign discovery.
- Object-affordance entities: collapsible/sliding floors, slamming walls, directional spikes, moving platforms, stairs, sawblades, checkpoints, fake/hidden blocks, and multi-anchor exit door.
- Non-mutating `WorldState.clone_for_planning()` snapshots, shared `GameSession` loop, and `AdaptiveAgent` lifecycle hooks (`on_events`, `on_attempt_end`).
- GitHub Actions CI workflow running `pytest` and headless checks.

Test Gate:
- `tests/test_smoke.py`, `tests/test_phase1_engine.py`, and `tests/test_pre_phase2_architecture.py` pass (`16/16`).

## Phase 2: Game UI, Visual Polish, and Level Physics Tuning (Completed - 21/21 tests)

Goal: Make the game look, feel, and play well for human players before building advanced AI planners.

Deliverables:
- Game screens and menus: title screen, level select, pause menu (`Esc`), level-clear screen, and campaign victory screen (`GameFlowController`).
- Visual upgrade: themed terrain blocks with brick seams and bevels, parallax pillars, ambient dust motes, glowing exit doors, distinct trap telegraphs, animated hooded adventurer (`CharacterRenderer` with stride/jump/fall poses, scarf physics, blink, and alarmed expression), clean top HUD bar, and 5 level themes (`amber_crypt`, `cobalt_vault`, `crimson_forge`, `emerald_ruins`, `obsidian_citadel`).
- Level physics and campaign: forgiving 4 px inset spike hitboxes (`SPIKE_HITBOX_INSET_PX`) and a 5-level starter campaign (`level_01_intro.json` through `level_05_trust_gauntlet.json`), extensible as more levels are added later.

Test Gate:
- UI state machine tests pass (title, level select, play, pause, level clear, victory transitions).
- Offscreen Pygame rendering tests cover all 5 levels, character poses, and all screen modes.
- Forgiving spike hitbox and downward crusher auto-proposal tests pass alongside all Phase 1 tests (`21/21`).

## Phase 3: Physics-Aware A* + RRT Fairness Coordinator and Smart Bot (Next)

Goal: Replace the stub in `FairnessCoordinator.verify_feasible_path` with real jump-physics reachability checks and add an A* bot player.

Deliverables:
- Jump-arc reachability graph and A* solver using `JUMP_VELOCITY`, `GRAVITY`, `MAX_RUN_SPEED`, and `COYOTE_TIME_SECONDS`.
- Continuous RRT fallback for moving platforms and dynamic door positions.
- Zone cooldown and action budget arbitration to stop trap spam.
- `AStarBotPlayer` (optimal) and `NoisyBotPlayer` (human-like reaction delay and timing variance).

Test Gate:
- Coordinator rejects level mutations that block the exit or create unjumpable gaps (`100%` detection on adversarial test cases).
- `AStarBotPlayer` clears static `level_01` and `level_02` headlessly.
- Average verification latency stays under `3 ms` per decision cycle.

## Phase 4: Full AI Agent Implementations

Goal: Replace baseline agent hooks with the full algorithms for all four adversary types.

Deliverables:
1. Spike Traps (`ThompsonSamplingSpikeAgent`): online Beta-Bernoulli bandit with contextual distance/velocity arms and regret tracking.
2. Moving Platforms and Saws (`KalmanFuzzyPlatformAgent`): NumPy 2D Kalman filter for trajectory prediction plus fuzzy logic rules for smooth speed adjustments.
3. Stairs and Baiting Door (`MCTSStairAgent`): UCT tree search scoring discrete stair/door states via Phase 3 A* path-length inflation.
4. Manipulator Walls and Floors (`GeneticWallAgent`): offline GA trainer (`scripts/train_ga.py`) evolving policies against bot runs and saving genomes to `policies/`.

Test Gate:
- Unit tests verify Kalman RMSE bounds, fuzzy output bounds, Thompson Sampling posterior convergence, MCTS UCT selection, and GA fitness gain over generations.

## Phase 5: Live AI Debug HUD and Director Pacing

Goal: Connect all four agents, coordinator pacing, and visual debugging tools for playtesting and demos.

Deliverables:
- `[F1]` debug overlay showing live A*/RRT path, Kalman landing prediction, Thompson arm probabilities, and MCTS scores.
- Director pacing rules limiting overlapping trap bursts across neighboring zones.

Test Gate:
- Multi-attempt end-to-end bot runs with all four agents active produce `0` unsolvable world states.

## Phase 6: Campaign Expansion, Benchmarks, and Report Data

Goal: Finish the multi-level campaign and generate experimental plots for the CS-272 submission.

Deliverables:
- Additional levels (`level_03`, `level_04`) scaling from single-agent rooms to full multi-agent coordination.
- Evaluation script (`scripts/evaluate.py`) generating Matplotlib plots: static vs. adaptive death/clear rates, Thompson regret curve, Kalman RMSE, and frame-time profile.

Test Gate:
- Full `pytest` suite passes across all levels and `scripts/evaluate.py` runs to completion.
