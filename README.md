# Trust Issues

**A six-stage platformer where the traps study how you play.**  
CS-272 · Artificial Intelligence · Python 3.11+ · pygame-ce

![Shifting Gauntlet gameplay with the player airborne between moving stairs and the trap agents announcing their targets](docs/shifting-gauntlet.jpg)

Jump early to clear a pit and a spike agent may target your landing. Dash through the next corridor and a wall agent may try to close it. In **Trust Issues**, the same arena lets you play against those agents, inspect their decisions, then hand the controls to a search algorithm or a trained neural network.

[Quick start](#quick-start) · [AI systems](#how-the-vault-reacts) · [Results](#can-the-network-beat-the-vault) · [Training guide](docs/experiments.md) · [Rights](LICENSE)

## Quick start

From a fresh checkout of `feature/standalone-rl`, run these commands in PowerShell at the repository root. Keep the checkout intact so the game can find its assets and levels.

```powershell
py -3.12 -m venv .venv/game
.\.venv\game\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
python -m trust_issues
```

On macOS or Linux, use `python3 -m venv .venv/game` and `source .venv/game/bin/activate` for the first two steps. If PowerShell blocks activation, invoke `.\.venv\game\Scripts\python.exe` directly in place of `python`.

### A two-minute team demo

1. Run `python -m trust_issues --level 4 --bot`. Watch how the planner changes direction to climb toward the portal.
2. Press **F3** or **Tab** and select **Agents**. Watch which trap wins a placement bid and which proposals the director rejects. Press **B** to take control.
3. Run `python -m trust_issues --level 4 --rl --rl-dir experiments/2026-12-27`. Watch the learned controller attempt the same stage. For a controlled comparison of layouts, use the seeded diagnostic below.

| Input | Action |
| --- | --- |
| A / D or arrow keys | Move |
| Space, W or Up | Jump. Release early for a shorter jump |
| Shift, K or X | Dash |
| R / Esc | Retry / pause |
| B / F3 | Toggle bot / inspect AI |
| F11 or Alt+Enter | Switch fullscreen and windowed play |

## How the vault reacts

The director observes velocity, jumps, dashes and landing patterns. Trap agents compete for placement and activation. The director checks the proposed geometry, enforces warning windows and tracks which agents contributed to a death. A* checks whether the layout has a plausible route under the jump model. Timing can still make a particular attempt difficult.

| System | Technique | Decision |
| --- | --- | --- |
| Player predictor | Kalman filtering and gravity simulation | Where is the player likely to land? |
| Spike agent | Thompson sampling | Which timing and range have worked against this player? |
| Wall agent | Genetic search | Which movement and warning parameters create pressure? |
| Moving platforms | Fuzzy logic | Should a platform carry, lure or disrupt the player? |
| Stairs | Monte Carlo tree search | Which stair arrangement should be proposed? |
| Trap director | Utility bids and A* reachability | Which proposals can activate together? |

### Three ways to run a bot

| Mode | Try it | How actions are chosen |
| --- | --- | --- |
| Planner | `python -m trust_issues --level 6 --bot` | Simulates movement and ranks future landings. |
| Hybrid | `python -m trust_issues --level 2 --hybrid` | A network trained on planner demonstrations ranks moves on stages 1–3. Stages 4–6 use the planner. |
| Standalone RL | `python -m trust_issues --level 5 --rl` | A separate policy per stage chooses from seven actions using current observations. No planner path, demonstrations or fallback. |

The standalone controller uses 37 inputs, 12 hidden units and seven action scores. Every eight ticks, or sooner when an alert changes, it chooses movement, jump or dash. Evolutionary policy search mutates the weights and rewards successful play. Training runs on CPU with the real physics and temporary saves.

## Can the network beat the vault?

**The target is 90 first-attempt clears out of 100 on every stage.** The frozen December 27, 2026 experiment below is a smaller diagnostic. Each controller saw seeds 90000–90009 with fresh memory and all trap agents active. The six checkpoints are separate from the bundled defaults and from ongoing local training.

| Stage | Checkpoint trial | Clears | What ended the other attempts |
| --- | ---: | ---: | --- |
| 1 · Warm Welcome | 37 | 6/10 | 2 pits, 1 spike, 1 timeout |
| 2 · Helpful Friends | 28 | 5/10 | 5 spikes |
| 3 · Pinch & Bait | 28 | 8/10 | 1 spike, 1 pit |
| 4 · Shifting Gauntlet | 32 | 0/10 | 7 pits, 3 spikes |
| 5 · Topsy-Turvy | 9 | 9/10 | 1 spike |
| 6 · Three-Tier Ascent | 32 | 0/10 | 7 spikes, 1 pit, 2 timeouts |

[Inspect all 60 attempts](experiments/2026-12-27/results.csv) · [View the frozen weights](experiments/2026-12-27) · [Read the experiment history](docs/experiments.md)

```powershell
# Reproduce the table, or append --levels 4 6 to isolate both climbs
python -m trust_issues.diagnose --directory experiments/2026-12-27 --seed 90000 --runs 10

# Run one bounded training round from the bundled policies
python -m trust_issues.league --output rl_runs/team-demo --rounds 1 --batch 8
```

### What to improve next

**Stage 4** tests the transition from the starting floor to the first ledge. No attempt in this sample landed a full tile above spawn. Reward stable landings and recovery after missed jumps. Track the fraction of runs that reach each tier.

**Stage 6** starts toward the left. The current terrain sensor samples 240 pixels to the right and only 40 to the left. Six attempts hit a spike at x = 522 on tick 132. On seed 90002 the policy kept running through three warning observations with jump available. Test symmetric terrain sensing and direction-relative hazard distances, then retrain and measure spike deaths on fresh layouts.

## Working on the project

| Start here | What lives there |
| --- | --- |
| [Director](src/trust_issues/director.py) | Game loop, trap coordination, placement checks and outcomes |
| [AI](src/trust_issues/ai) | Planner, perception, neural policies and reachability |
| [Entities](src/trust_issues/entities) and [levels](levels) | Player physics, moving objects and six maps |
| [Trainer](src/trust_issues/league.py) and [diagnostics](src/trust_issues/diagnose.py) | Checkpoints, validation and per-attempt measurements |
| [Tests](tests) | Headless gameplay, controller isolation and training checks |

Run these checks before sharing changes. Keep local training runs in `rl_runs/`. Use separate output folders for concurrent experiments and never replace bundled weights on the strength of training scores alone.

```powershell
python -m ruff check src tests
python -m pytest -q
python -m trust_issues --headless --level 4 --rl --ticks 180
```

## Rights and permissions

© 2026 the respective Trust Issues contributors. **All rights reserved.** Request written permission before reuse. See [LICENSE](LICENSE) for the full notice. Third-party materials retain their own terms, including the [bundled font license](assets/fonts/OFL.txt).
