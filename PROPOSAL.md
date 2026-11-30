# Project Proposal: AI-Powered 2D Ragebait Game

**Course:** CS-272 — Artificial Intelligence  
**Faculty:** Faculty of Computing  
**Instructor:** Dr. Mehwish Awan  

| Team Member | Registration No. |
| :--- | :--- |
| **M. Nehan** | 541819 |
| **M. Sohaib Rafiq** | 547343 |
| **M. Sannan Sarwar** | 548910 |

---

## 1. Motivation and Problem Statement

Traditional 2D platformers rely on static obstacle layouts and scripted enemy patrols. Once a player memorizes the sequence of hazards, the challenge collapses into muscle memory. Existing "ragebait" or troll platformers attempt to subvert expectations with surprise traps, yet their traps remain deterministic and identical across every run and every player—once triggered once, the surprise is gone.

This project proposes an **adaptive AI-powered 2D ragebait platformer** in which the level environment itself acts as a coordinated adversary. Walls shift, spike traps adjust their activation timing, moving platforms alter trajectories to bait mistimed jumps, and stairways reconfigure in response to predicted player movement.

The central AI engineering problem is **balancing adversarial unpredictability with provable fairness**:
- If agents act purely greedily or independently, they can soft-lock the level or create impossible traps, making the game feel broken rather than clever.
- Therefore, all environmental adaptations must be governed by a **Coordination and Fairness Layer** that resolves agent conflicts, enforces human reaction-time telegraphing, and verifies that a physically feasible path to the goal remains open before any change is committed.

---

## 2. Core Features

1. **Deterministic 2D Platformer Engine:**
   - Fixed-timestep physics (`60 Hz`) supporting horizontal movement, variable/fixed jumping, gravity, AABB collisions, hazards, checkpoints, and level goals.
   - Physics decoupled from rendering so AI training and verification can run headless at high speed.
2. **Four Adaptive Environmental Agents:**
   - **Manipulator Walls:** Shift boundaries or extend/retract blockers to close easy routes and force riskier paths.
   - **Spike Traps:** Adapt activation timing and trigger lead windows to punish predictable player habits.
   - **Moving Platforms:** Predict player jump trajectories and subtly adjust speed/phase to disrupt expected landings.
   - **Stair Manipulators:** Reconfigure discrete stair segments to lengthen or complicate accessible routes.
3. **Predictive Player Modeling:**
   - Agents respond to **predicted future player states** (position, velocity, jump phase) rather than reacting purely to current coordinates.
4. **Coordination & Fairness Layer:**
   - Arbitrates conflicting actions across agents using spatial/temporal cooldown budgets.
   - Enforces a strict **Fairness Contract** (telegraphing delay before hazard activation + physics-aware reachability verification) before committing any state change.
5. **Progressive Multi-Level Design:**
   - Multiple handcrafted base levels with increasing agent density and multi-agent interactions (starting with single-agent introductions and scaling to full 4-agent coordination).
6. **Automated Bot Players & Live Debug View:**
   - **Test/Training Bots:** Both an optimal path-following bot and a noisy human-like bot (with reaction delay and timing variance) used for offline GA evolution, Thompson Sampling evaluation, and automated solvability regression tests.
   - **Debug Overlay (Toggleable):** Displays Kalman predicted trajectory, Thompson Sampling arm posteriors, MCTS search scores, GA wall policies, and the Coordinator's live verified RRT/A\* escape path.

---

## 3. Technical Architecture & AI Techniques

### 3.1 Component Summary

| Component | AI Technique | Role & Behavior |
| :--- | :--- | :--- |
| **Manipulator Walls** | **Genetic Algorithm (GA)** | Evolves wall placement and trigger-response strategies offline against simulated bot players to maximize disruption without causing unsolvable states. |
| **Spike Traps** | **Thompson Sampling** | Models activation timing offsets as a Multi-Armed Bandit with Beta posteriors, learning effective trap timings online from minimal player attempts/deaths. |
| **Moving Platforms** | **Kalman Filter + Fuzzy Logic** | Kalman Filter estimates player state `[x, y, vx, vy]` and predicts future landing points; Fuzzy Logic smoothly adjusts platform velocity/offset to bait misses without teleporting. |
| **Stair Manipulators** | **Monte Carlo Tree Search (MCTS)** | Searches discrete stair configurations (extended/retracted/shifted segments) using UCT to maximize route disruption while preserving solvability. |
| **Coordinator & Verifier** | **Physics-Aware RRT + A\*** | Resolves agent conflicts and verifies a jump-feasible path exists from the player's state to the goal before any environmental change is applied. |

---

### 3.2 Detailed Agent Specifications

#### A. Manipulator Walls — Genetic Algorithm (Offline Evolution)
- **Genome:** Encodes wall trigger zones, shift offsets, movement durations, and activation cooldowns for a given level layout.
- **Fitness Function:** Evaluated headlessly across a suite of bot runs:
  - *Rewards:* Induced bot deaths, forced detours (increased path length/time), and near-miss pressure.
  - *Penalties:* Proposed moves rejected by the Coordinator (invalid/unfair states) and excessive idle/no-op configurations.
- **Runtime:** The best evolved policy per level is loaded at runtime and proposes discrete wall shifts when triggered.

#### B. Spike Traps — Thompson Sampling (Online Bandit Adaptation)
- **Arms:** Discretized activation strategies (e.g., lead-time/delay offsets `τ ∈ {0 ms, 100 ms, 200 ms, 350 ms}` or trigger proximity thresholds).
- **Update Rule:** Each trap maintains `Beta(α_i, β_i)` priors per arm.
  - *Success (`α_i += 1`):* Trap catches the player or forces an evasive abort/fall within its influence window.
  - *Failure (`β_i += 1`):* Player clears the trap cleanly without hesitation.
- **Advantage:** Adapts within a handful of attempts to the specific player's movement speed and jump rhythm.

#### C. Moving Platforms — Kalman Filter + Fuzzy Logic
- **State Prediction (Kalman Filter):** Tracks player state vector $\mathbf{x}_k = [x, y, v_x, v_y]^T$ under a gravity-aware motion model and projects landing position $(\hat{x}, \hat{y})$ at horizon $\Delta t$.
- **Control (Fuzzy Inference System):**
  - *Inputs:* Predicted horizontal landing offset (`left`, `center`, `right`), vertical gap to platform (`approaching`, `level`, `above`), and player jump commitment (`grounded`, `ascending`, `descending`).
  - *Output:* Smooth platform velocity modifier (`retreat_fast`, `nudge_away`, `hold`, `bait_closer`).
- **Fairness Constraint:** Bounded acceleration/speed prevents sudden teleportation, keeping platforms learnable yet deceptive.

#### D. Stair Manipulators — Monte Carlo Tree Search (MCTS)
- **State Space:** Discrete configuration vector of controllable stair segments (e.g., `{extended, retracted, half_step}`).
- **Tree Policy:** UCT selection balancing exploration of unseen stair layouts with exploitation of high-disruption layouts.
- **Rollout Evaluation:** Scores candidate stair states by path-length inflation and jump difficulty (via fast A\* queries), discarding states that fail reachability checks.

#### E. Coordinator & Fairness Layer — Physics-Aware RRT + A\*
Standard grid A\* ignores gravity and jump arcs; therefore, the Coordinator enforces **kinodynamic reachability** grounded in the player's exact jump height, horizontal speed, and gravity:
1. **Arbitration & Budget:** Each tick or trigger event, candidate actions from the 4 agents are ranked by disruption score and filtered by a local cooldown/disruption budget so multiple traps do not stack unfairly at the same choke point.
2. **Fairness Contract (Pre-Commit Checks):**
   - **No Instant Hitbox Overlap:** Walls and spikes cannot activate inside or within safety margin of the player's current AABB.
   - **Telegraph Window:** Every lethal or path-blocking change enters a visible `WARNING` state (`>= 250 ms`) before becoming active.
   - **Solvability Verification (RRT + A\*):** Constructs/queries a jump-feasible navigation graph (and RRT fallback for continuous platform positions) from the player's current/anchor region to the level goal in the *proposed* post-action world state. If no valid path exists, the proposal is rejected.

---

## 4. Technology Stack

- **Language:** Python 3.12+
- **Game Loop & Rendering:** `pygame-ce` (or `pygame`) for 60 FPS 2D rendering, input handling, and debug overlays.
- **Scientific Computing:** `numpy` for Kalman Filter matrices, GA vectorization, and sampling.
- **Testing & Verification:** `pytest` for deterministic physics tests, solvability guarantees, and AI unit benchmarks.
- **Architecture Principle:** Strict separation between `engine` (headless simulation), `agents` / `coordinator` (pure Python + NumPy AI), `bots` (automated players), and `ui` (Pygame renderer + debug HUD).

---

## 5. Evaluation Plan & Success Metrics

To rigorously evaluate the AI systems for CS-272, we will benchmark the adaptive system against a static baseline across automated bot runs and human playtests:

1. **Fairness / Solvability Guarantee:** `100%` of Coordinator-approved world states must retain a verified feasible path to the goal.
2. **Adaptation Effectiveness (Bot Benchmarks):** Measure death rate, completion time, and path-length inflation across Static Levels vs. Single-Agent vs. Full Coordinated AI Levels.
3. **Thompson Sampling Convergence:** Track cumulative regret and hit-rate improvement across `N = 20` consecutive player/bot attempts.
4. **Kalman Prediction Accuracy:** Measure landing-point Root Mean Square Error (RMSE) across jump arcs.
5. **Real-Time Frame Budget:** Maintain `60 FPS` (`<= 16.6 ms` total frame time), with Coordinator verification amortized/cached under `3 ms` per decision cycle.

---

## 6. Phased Implementation Roadmap

| Phase | Milestone | Key Deliverables |
| :--- | :--- | :--- |
| **Phase 1** | **Core 2D Engine & Level Format** | Deterministic physics, player controller, tile/platform collisions, JSON level loader, playable static test level. |
| **Phase 2** | **Bots & Fairness Coordinator** | Physics-aware A\* + RRT reachability verifier, Fairness Contract (telegraphing + conflict budget), optimal & noisy bots. |
| **Phase 3** | **Individual AI Agents** | Implement and unit-test Spike (Thompson Sampling), Platform (Kalman + Fuzzy), Stair (MCTS), and Wall (GA offline trainer). |
| **Phase 4** | **Integration & Debug View** | Connect all 4 agents through Coordinator, build toggleable live AI debug HUD (paths, predictions, posteriors). |
| **Phase 5** | **Levels, Experiments & Report** | Build progressive levels (Levels 1–4), run bot/human evaluation experiments, collect plots/metrics, finalize CS-272 report. |

---

## 7. Suggested Team Division

| Member | Reg. No. | Primary Ownership |
| :--- | :--- | :--- |
| **M. Nehan** | 541819 | Core 2D Platformer Engine, Physics, Level System, Debug Renderer |
| **M. Sohaib Rafiq** | 547343 | Coordinator & Fairness Layer (Physics-Aware RRT + A\*), Automated Bot Players, Evaluation Suite |
| **M. Sannan Sarwar** | 548910 | Adaptive Agents (GA Walls, Thompson Sampling Spikes, Kalman+Fuzzy Platforms, MCTS Stairs) |

*(Roles can be adjusted by the team as development progresses; all members collaborate on integration, level balancing, and final experiments.)*
