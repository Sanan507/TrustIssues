# System Architecture — TrustIssues (AI-Powered 2D Ragebait Game)

This document explains how the codebase is structured, how the deterministic game engine interacts with the AI agents and Fairness Coordinator, and how to extend maps, objects, and AI models cleanly.

---

## 1. High-Level Design Principles

1. **Strict Headless / UI Separation:**
   The `engine`, `agents`, `coordinator`, and `bots` packages never import `pygame`. Simulation runs identically at `60 Hz` (`DT = 1/60`) whether rendered on screen or executed headlessly for Genetic Algorithm training, MCTS rollouts, and `pytest` benchmarks.
2. **Object-Affordance Model (No Hardcoded Traps):**
   Levels declare *manipulable environmental objects* (`floors`, `walls`, `spikes`, `platforms`, `stairs`, `sawblades`, `goal` anchors) along with allowed movement bounds and `ai_controllable` flags. AI agents inspect object affordances dynamically rather than hardcoding level-specific coordinates.
3. **Propose → Arbitrate → Verify → Commit:**
   AI agents never mutate `WorldState` directly. Every tick, agents submit `ActionProposal` objects to the `FairnessCoordinator`, which enforces telegraphing, safety margins, local disruption budgets, and physics-aware reachability before committing changes.

---

## 2. Module Map

```text
src/ai2dgame/
├── config.py                 # Physics constants, player feel tuning, fairness limits
├── session.py                # Shared GameSession loop (agents -> coordinator -> physics -> hooks)
├── main.py                   # CLI entry point (interactive Pygame or --headless bot run)
├── engine/
│   ├── models.py             # WorldState (+ clone_for_planning), PlayerState, affordances, CameraState
│   ├── physics.py            # Deterministic 60Hz kinematics (coyote, jump buffer, corner correction)
│   └── level_loader.py       # Pydantic-validated JSON level schema & campaign discovery
├── agents/
│   ├── base.py               # AdaptiveAgent ABC (propose, on_events, on_attempt_end)
│   ├── wall_ga.py            # Genetic Algorithm (walls & collapsible/sliding floors)
│   ├── spike_ts.py           # Thompson Sampling (Beta-Bernoulli spike timing + online updates)
│   ├── platform_kf_fuzzy.py  # 2D Kalman Filter + Fuzzy Logic (platforms & sawblades)
│   └── stair_mcts.py         # Monte Carlo Tree Search (stairs, floors & baiting door)
├── coordinator/
│   └── fairness.py           # Fairness Contract, conflict arbitration, non-mutating verification
├── bots/
│   └── bot_player.py         # Optimal & noisy human-like test/training bots
└── ui/
    ├── renderer.py           # Pygame renderer: 2D camera, animations, particles, shake, debug HUD
    └── sfx.py                # Procedural retro sound effects via NumPy + pygame.mixer
```

---

## 3. Tick Execution Pipeline (`60 Hz`)

Every simulation step follows this exact order:

```text
[Human / Bot Input] ──► (1) Agents inspect WorldState & submit ActionProposals
                              │
                              ▼
                        (2) FairnessCoordinator ranks, filters (telegraph,
                            hitbox safety, action budget, reachability), & commits
                              │
                              ▼
                        (3) step_world(world, input, DT) updates hazards,
                            floors, platforms, saws, player physics & death/goal
                              │
                              ▼
                        (4) PygameRenderer draws world, particles, shake & debug HUD
```

---

## 4. Object-Affordance Catalog (Level Devil Mechanics)

Levels in `levels/*.json` are validated by `LevelSchema` in `engine/level_loader.py`:

| Object List | Key Fields | Lifecycle / AI Manipulation |
| :--- | :--- | :--- |
| `solids` | `x, y, w, h` | Immutable terrain blocks |
| `floors` | `id, x, y, w, h, collapsible, slide_dx, ai_controllable` | Can crack/telegraph (`WARNING`), drop open into a pit (`OPEN`), and optionally recover |
| `walls` | `id, x, y, w, h, min_offset_x/y, max_offset_x/y, ai_controllable` | Can telegraph and slam/shift within bounds; crushes player if pinned against solid |
| `spikes` | `id, x, y, w, h, direction, ai_controllable` | Directional (`up`, `down`, `left`, `right`); cycles `IDLE -> WARNING -> ACTIVE -> COOLDOWN` |
| `platforms` | `id, x, y, w, h, min_x, max_x, vx, ai_controllable` | Carries player horizontally; AI modulates velocity smoothly within bounds |
| `stairs` | `id, x, y, w, h, extended, ai_controllable` | Toggles solid/retracted after telegraph window |
| `saws` | `id, x, y, radius, end_x, end_y, speed, ai_controllable` | Patrols along segment; AI can reverse or modulate speed |
| `fake_blocks` | `id, x, y, w, h, kind` (`hidden` / `passable`) | Hidden blocks pop solid on upward bump; passable bridges drop the player through |
| `goal` | `x, y, w, h, alt_anchors` | Exit door; AI can relocate it once to an `alt_anchor` after telegraphing if reachable |
| `checkpoints` | `id, x, y, w, h` | Updates respawn coordinates when touched |

---

## 5. Player Physics, Camera & Kinematics

Tuned in `config.py` and `engine/physics.py` for crisp precision platforming:
- **Horizontal Acceleration & Friction:** Separate ground and air acceleration (`GROUND_ACCEL`, `AIR_ACCEL`) up to `MAX_RUN_SPEED = 270 px/s`.
- **Coyote Time (`0.09 s`):** Player can still jump briefly after stepping off a ledge.
- **Jump Buffering (`0.10 s`):** Pressing jump slightly before touching ground triggers immediately on landing.
- **Corner Correction (`6 px`):** Nudges the player past small ceiling-edge clips on upward jumps.
- **Variable Jump Height:** Releasing jump early scales upward velocity (`JUMP_CUT_MULTIPLIER = 0.5`).
- **2D Camera (`CameraState`):** Smoothly tracks the player and clamps to arbitrary world dimensions (`>= 1080x600`).
- **Max Jump Envelope:** With `JUMP_VELOCITY = -560 px/s` and `GRAVITY = 1450 px/s^2`, peak jump height is `~108 px` and flat horizontal jump span is `~208 px`. Keep required gaps within `<= 150 px` and step heights within `<= 90 px`.

---

## 6. How to Add a New Level or Agent

### Adding a Level
1. Create `levels/level_02_<name>.json` following `levels/level_01_intro.json`.
2. Validate it automatically by running `python -m pytest -v` (or `load_level(...)` which runs Pydantic validation).
3. Test interactively with `python -m ai2dgame.main --level levels/level_02_<name>.json`.

### Adding or Upgrading an AI Agent
1. Subclass `AdaptiveAgent` in `src/ai2dgame/agents/`.
2. Return `list[ActionProposal]` using only `WorldState` reads (no direct state mutation!).
3. Register the agent in `main.py` and write unit tests in `tests/`.
