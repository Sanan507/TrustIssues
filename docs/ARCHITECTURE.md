# System Architecture

This document covers the code layout, simulation loop, level object types, and physics tuning.

## 1. Design Rules

1. Headless/UI split: `engine`, `agents`, `coordinator`, `bots`, and `session` do not import `pygame`. The same 60 Hz physics loop (`DT = 1/60`) runs for interactive play, bots, GA training, and tests.
2. Object-affordance levels: Levels declare manipulable objects (`floors`, `walls`, `spikes`, `platforms`, `stairs`, `saws`, `goal` anchors) with movement bounds and `ai_controllable` flags. Agents query object capabilities dynamically instead of hardcoding level coordinates.
3. Propose -> Arbitrate -> Verify -> Commit: Agents never mutate `WorldState` directly. Each tick, agents submit `ActionProposal` objects to `FairnessCoordinator`, which checks telegraph timers, safety margins, action budgets, and path feasibility on a cloned state before committing changes.

## 2. Package Layout

```text
src/ai2dgame/
  config.py                 Physics constants, player feel values, fairness limits
  session.py                Shared GameSession loop (agents -> coordinator -> physics -> hooks)
  main.py                   CLI entry point (interactive window or --headless run)
  engine/
    models.py               WorldState (+ clone_for_planning), entities, CameraState
    physics.py              60 Hz AABB physics (coyote time, jump buffer, corner correction)
    level_loader.py         Pydantic JSON schema validation and campaign discovery
  agents/
    base.py                 AdaptiveAgent ABC (propose, on_events, on_attempt_end)
    wall_ga.py              Genetic Algorithm for walls and collapsible/sliding floors
    spike_ts.py             Thompson Sampling for spike timing with online posterior updates
    platform_kf_fuzzy.py    2D Kalman Filter + Fuzzy Logic for platforms and sawblades
    stair_mcts.py           Monte Carlo Tree Search for stairs and baiting exit door
  coordinator/
    fairness.py             Fairness checks, conflict arbitration, non-mutating verification
  bots/
    bot_player.py           Automated test and training bot controller
  ui/
    character.py            Pixel-art character renderer (stride/jump poses, scarf, expressions)
    pixel_art.py            540x300 virtual buffer helpers and pixel sprite/panel builders
    renderer.py             2x nearest-neighbor Pygame renderer with per-object animations
    screens.py              Headless-testable screen flow controller and level card metadata
    sfx.py                  Retro sound effects generated with NumPy and pygame.mixer
    themes.py               Color palettes for the 5 starter campaign themes
```

## 3. Tick Execution Order (60 Hz)

1. `GameSession.step(player_input, dt)` clears stale events.
2. Each `AdaptiveAgent.propose(world, dt)` returns candidate `ActionProposal` objects.
3. `FairnessCoordinator.arbitrate_and_apply(world, proposals)` ranks proposals, checks safety margins and telegraph windows, validates reachability on `world.clone_for_planning()`, and commits approved changes.
4. `step_world(world, player_input, dt)` advances object timers, moving platforms, sawblades, player kinematics, collisions, and death/goal checks.
5. `agent.on_events(world, events)` delivers tick events back to agents (and `agent.on_attempt_end(world)` runs on death, goal, or manual reset).
6. `PygameRenderer.draw(...)` renders the camera-clamped world, effects, and optional debug overlay.

## 4. Level Object Types and Campaign

The starter campaign ships with 5 levels (`levels/level_01_*.json` through `levels/level_05_*.json`) and automatically discovers additional `level_*.json` files added later. Levels are validated by `LevelSchema` in `src/ai2dgame/engine/level_loader.py` and accept a `theme` key (`amber_crypt`, `cobalt_vault`, `crimson_forge`, `emerald_ruins`, or `obsidian_citadel`).

| Key | Fields | Behavior |
| :--- | :--- | :--- |
| `solids` | `x, y, w, h` | Static terrain blocks |
| `floors` | `id, x, y, w, h, collapsible, slide_dx, recover_seconds, ai_controllable` | Can telegraph (`WARNING`) then drop open or slide horizontally before recovering |
| `walls` | `id, x, y, w, h, min_offset_x/y, max_offset_x/y, move_speed, ai_controllable` | Telegraphs and moves within offset limits; crushes player if pinned against solid |
| `spikes` | `id, x, y, w, h, direction, ai_controllable` | Directional (`up`, `down`, `left`, `right`); cycles `IDLE -> WARNING -> ACTIVE -> COOLDOWN` |
| `platforms` | `id, x, y, w, h, min_x, max_x, vx, ai_controllable` | Moves between `min_x` and `max_x` and carries player horizontally |
| `stairs` | `id, x, y, w, h, extended, ai_controllable` | Toggles solid/retracted after telegraph delay |
| `saws` | `id, x, y, radius, end_x, end_y, speed, ai_controllable` | Patrols along line segment; speed can be adjusted |
| `fake_blocks` | `id, x, y, w, h, kind` | `hidden` turns solid on upward bump; `passable` looks solid until touched |
| `goal` | `x, y, w, h, alt_anchors` | Exit door; can relocate once to an `alt_anchor` after telegraphing |
| `checkpoints` | `id, x, y, w, h` | Updates respawn coordinates when touched |

## 5. Physics and Camera Reference

Current constants in `src/ai2dgame/config.py`:
- Run speed: `MAX_RUN_SPEED = 270 px/s` with separate ground and air acceleration/deceleration.
- Coyote time: `0.09 s` grace period after stepping off a ledge.
- Jump buffer: `0.10 s` input buffer before landing.
- Corner correction: `6 px` horizontal nudge when clipping a ceiling edge while rising.
- Variable jump height: releasing jump early scales upward velocity by `0.5`.
- Jump envelope: `JUMP_VELOCITY = -560 px/s` and `GRAVITY = 1450 px/s^2` give roughly `108 px` peak height and `208 px` flat horizontal span. Keep required gaps under `150 px` and step heights under `90 px`.
- Camera: `CameraState` tracks the player smoothly and clamps to world bounds (`1080x600` viewport).

## 6. Adding Levels and Agents

To add a level:
1. Add `levels/level_0X_name.json` matching `LevelSchema`.
2. Run `python -m pytest -v` to validate the schema and run headless checks.
3. Playtest with `python -m ai2dgame.main --level levels/level_0X_name.json`.

To add or modify an agent:
1. Subclass `AdaptiveAgent` in `src/ai2dgame/agents/`.
2. Return `list[ActionProposal]` from `propose` and optionally implement `on_events` / `on_attempt_end`.
3. Register the agent in `build_default_agents()` in `src/ai2dgame/session.py` and add tests in `tests/`.
