# Trust Issues

A six-stage Python platformer for **CS-272 · Artificial Intelligence**. The traps watch where you land. Jump past a hole and the spike agent can bid for the tile under your next jump.

[Play](#play) · [Compare bots](#compare-bots) · [Explore six stages](#explore-six-stages) · [Train](#train) · [Code](#code)

![Shifting Gauntlet. The explorer is mid-jump while the spike and pit agents announce their targets.](docs/shifting-gauntlet.jpg)

## Play

From the repository root on Windows, with Python 3.12 installed:

```powershell
py -3.12 -m venv .venv/game
.\.venv\game\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\game\Scripts\python.exe -m trust_issues
```

For the shorter commands below, activate the environment with `.\.venv\game\Scripts\Activate.ps1` or substitute the full interpreter path for `python`.

<details>
<summary>macOS and Linux setup</summary>

Use Python 3.11 or later. Keep the checkout intact so the game can find the maps and artwork.

```sh
python3 -m venv .venv/game
source .venv/game/bin/activate
python -m pip install -e ".[dev]"
python -m trust_issues
```

</details>

<details>
<summary>Keyboard controls</summary>

| Action | Keys |
| --- | --- |
| Move | A / D or arrow keys |
| Jump | Space, W or Up. Release early for a shorter jump. |
| Dash | Shift, K or X |
| Retry / pause | R / Esc |
| Toggle bot | B |
| Inspect agents | F3 or Tab |
| Fullscreen | F11 or Alt+Enter |

</details>

## Compare bots

Start with **Shifting Gauntlet**. Watch the planner climb, then run the standalone policy. Press **F3 → Agents** to see which trap wins a bid. Press **B** to take over.

| Controller | Command | What decides the next move |
| --- | --- | --- |
| Planner | `python -m trust_issues --level 4 --bot` | Simulated jumps and landings |
| Hybrid | `python -m trust_issues --level 2 --hybrid` | A network trained on planner examples ranks moves on stages 1–3. The planner handles stages 4–6. |
| Standalone | `python -m trust_issues --level 4 --rl` | A stage-specific network selects one of seven actions without planner help. |

<details>
<summary>How do the traps decide where to strike?</summary>

| System | Technique | Decision |
| --- | --- | --- |
| Player predictor | Kalman filtering and gravity simulation | Where might the player land? |
| Spike agent | Thompson sampling | Which timing and range worked previously? |
| Wall agent | Genetic search | Which movement and warning parameters create pressure? |
| Moving platforms | Fuzzy logic | Carry, lure or disrupt? |
| Stairs | Monte Carlo tree search | Which stair arrangement should be proposed? |
| Director | Utility bids and A* reachability | Which proposals can activate together? |

The director checks whether the geometry admits a route under a simplified jump model. A route can still be difficult to time. The standalone player never receives the director’s path.

</details>

## Explore six stages

Open a stage to inspect the failures and rerun specific attempts. These are **frozen baseline results** from December 27, 2026, before the vision upgrade. Each stage used ten first attempts with fresh memory and seeds 90000–90009.

<details>
<summary><strong>1 · Warm Welcome</strong> — 6/10 clears</summary>

Seeds 90000 and 90003 ended in the same pit at x = 550. On 90002 the bot reached the portal in 274 ticks.

```powershell
python -m trust_issues.diagnose --directory experiments/2026-12-27 --levels 1 --seed 90000 --runs 4
```

[Map](levels/level_1.json) · [Frozen weights](experiments/2026-12-27/stage1.json)

</details>

<details>
<summary><strong>2 · Helpful Friends</strong> — 5/10 clears</summary>

All five failures were spikes. On adjacent seeds 90000 and 90001 the same policy went from a spike hit to a clear.

```powershell
python -m trust_issues.diagnose --directory experiments/2026-12-27 --levels 2 --seed 90000 --runs 2
```

[Map](levels/level_2.json) · [Frozen weights](experiments/2026-12-27/stage2.json)

</details>

<details>
<summary><strong>3 · Pinch & Bait</strong> — 8/10 clears</summary>

The two misses were different. The bot hit a spike at tick 86 on 90007 and fell into a pit at tick 186 on 90008.

```powershell
python -m trust_issues.diagnose --directory experiments/2026-12-27 --levels 3 --seed 90007 --runs 2
```

[Map](levels/level_3.json) · [Frozen weights](experiments/2026-12-27/stage3.json)

</details>

<details>
<summary><strong>4 · Shifting Gauntlet</strong> — 0/10 clears</summary>

Seven pits and three spike hits. The bot never landed a full tile above spawn. On 90003, 90007 and 90008 it fell at the far right edge on tick 216.

```powershell
python -m trust_issues.diagnose --directory experiments/2026-12-27 --levels 4 --seed 90007 --runs 2
```

[Map](levels/level_4.json) · [Frozen weights](experiments/2026-12-27/stage4.json)

</details>

<details>
<summary><strong>5 · Topsy-Turvy</strong> — 9/10 clears</summary>

Only seed 90008 ended in a spike hit. The next attempt finished with the player near the ceiling at y = 126.

```powershell
python -m trust_issues.diagnose --directory experiments/2026-12-27 --levels 5 --seed 90008 --runs 2
```

[Map](levels/level_5.json) · [Frozen weights](experiments/2026-12-27/stage5.json)

</details>

<details>
<summary><strong>6 · Three-Tier Ascent</strong> — 0/10 clears</summary>

Six runs ended at x = 522 on tick 132. On seed 90002 the bot kept moving left after three spike warnings with jump available. The other four attempts ended in one spike hit, one pit and two timeouts.

```powershell
python -m trust_issues.diagnose --directory experiments/2026-12-27 --levels 6 --seed 90002 --runs 3
```

[Map](levels/level_6.json) · [Frozen weights](experiments/2026-12-27/stage6.json)

</details>

[All 60 attempts](experiments/2026-12-27/results.csv) · [Reproduce the full benchmark](docs/experiments.md#original-standalone-controller)

## Train

The original sensor looked 240 pixels right and 40 left. Stage 6 starts toward the left. The expanded controller reads **240 pixels in each direction** and tracks spikes on both sides. A 32-unit layer and a 16-unit layer adjust the original network’s action scores. On stages 4 and 6, height earns points only after three consecutive supported ticks.

<details open>
<summary>Practise the climbs with reverse curriculum learning</summary>

Start from a stopped full-network PPO run with six checkpoints and a progress file. Levels 4 and 6 begin near the exit and work back toward the original spawn. The other levels keep their ordinary training or qualification status.

```powershell
python -m trust_issues.ppo --curriculum --warm-start rl_runs/full_ppo --output rl_runs/curriculum --until-target
```

The log separates **focus** (the current lesson) from **original** (practice from spawn). Only independent full-level validation and test runs count toward the target. [Lesson schedule and checkpoint recovery](docs/experiments.md#reverse-curriculum)

</details>

<details>
<summary>Fine-tune the existing bot with PPO</summary>

Use PyTorch to tune every layer of the standalone bot. Start from a folder containing six saved policies. If you have no local run yet, omit `--warm-start rl_runs/ppo/best` to start from the bundled policies.

```powershell
python -m pip install -e ".[training]"
python -m trust_issues.ppo --full-network --warm-start rl_runs/ppo/best --output rl_runs/full_ppo --until-target
```

Stop with Ctrl+C and repeat the command to resume. Use a new output directory for a different starting model. To watch a saved stage while training, run the following in another terminal.

```powershell
python -m trust_issues --rl --rl-dir rl_runs/full_ppo --level 4
```

[How PPO learns and how to read the results](docs/experiments.md#ppo-fine-tuning)

</details>

<details>
<summary>Run one short evolutionary experiment</summary>

```powershell
python -m trust_issues.league --expanded --output rl_runs/demo --rounds 1 --batch 4
python -m trust_issues --rl --rl-dir rl_runs/demo --level 4
```

Training runs on CPU and keeps the bundled models unchanged. The game generates layouts on demand from 10,000 training seeds per stage. Each batch uses 16 of them plus four retained practice layouts.

</details>

<details>
<summary>Run evolutionary search until each stage clears 90 of 100 fresh attempts</summary>

```powershell
python -m trust_issues.league --expanded --output rl_runs/vision --until-target --batch 4
```

Use one process per output folder. Stop with Ctrl+C and rerun the same command to resume. The search can run indefinitely. The trainer saves stage files and records validation in `progress.json`. Training scores alone cannot pass the final test.

</details>

[Training protocol and checkpoint formats](docs/experiments.md) · [Vision](src/trust_issues/ai/vision.py) · [Rewards](src/trust_issues/train_rl.py)

## Code

[Director](src/trust_issues/director.py) · [Controllers](src/trust_issues/ai) · [Physics](src/trust_issues/entities) · [Maps](levels) · [Tests](tests)

```powershell
python -m ruff check src tests
python -m pytest -q
python -m trust_issues --headless --level 4 --rl --ticks 180
```

© 2026 the respective Trust Issues contributors. **All rights reserved.** Request written permission before reuse. [Rights notice](LICENSE) · [Font license](assets/fonts/OFL.txt)
