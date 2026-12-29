# Controller experiments and reproduction notes

[Back to the game](../README.md)

## Human play and trap learning

Each level keeps its own opponent profile in the local save. The profile represents whoever plays on that save. It stores counts only. A committed trap warning starts a 700 ms observation window. The first jump or dash from 80 ms onward counts as a response. A complete window without either action counts as "hold", even if the player kept running. An overlapping warning replaces an unfinished window. These observations describe timing and cannot prove what caused a jump.

After three observations, a response that accounts for at least 60% of the sample defines the style. Otherwise the style is mixed. A contextual bandit (UCB1) chooses among the four existing ambush plans for that style, excluding the last plan. It tries unused options before balancing the observed hit rate against uncertainty. The plan gets one point for a recent, verified team hit and zero for a player clear after an activation. Unrelated deaths do not update the plan score. Counts decay to keep old habits from dominating.

Individual trap types also track responses. A familiar decoy gets a small bid bonus if players tend to jump or dash after its warnings. A linked spike can bid higher near a predicted landing, and a wall ahead can do the same during a fast dash. The original route check, cooldowns, warning lengths and overlap limits still apply.

Headless training, planner runs and neural runs bypass this profile. Turning on bot control discards the current human sample. The existing trap team and its older learning systems remain active. To reproduce the new checks, run `python -m pytest tests/test_opponent.py tests/test_trap_team.py -q`.

## Reverse curriculum

Run from a stopped full-network PPO experiment. The first launch copies the actor, critic, Adam moments, trial counters, best checkpoints, validation seed cursor and qualified stages into a separate folder. Keep one writer per folder. Repeat the command to resume. Use `--rounds 1` instead of `--until-target` for a bounded round.

```powershell
python -m trust_issues.ppo --curriculum --warm-start rl_runs/full_ppo --output rl_runs/curriculum --until-target
```

### Reading a lesson

Only stages 4 and 6 use training-only starting positions. Their maps mirror one another. The agent receives the usual observations and tries to reach the real portal. It gets no route, target waypoint, demonstration or planner action. An obstructed starting band falls back to the original spawn. All traps stay enabled.

| Lesson | Starting region |
| --- | --- |
| 0 and 1 | Exit platform, first near the portal and then farther away |
| 2 | Across the upper gap |
| 3 | Raised side ledge |
| 4 and 5 | Two sides of the middle gap |
| 6 and 7 | Lower climbing ledges |
| 8 | Ground floor near the first climb |
| 9 | Original spawn |

In a default batch, five attempts practise the current lesson, two revisit earlier lessons and one starts at the original spawn. Lesson 0 uses seven focused attempts because it has no earlier lesson. At lesson 9 the focused attempts also start from spawn.

After at least 15 focused attempts, each stage advances at 70% clears or higher and steps back below 20%. Reviews and blocked starts do not count toward this decision.

Lesson 4 adds an intermediate step. Below 20%, practice moves closer to the ledge on the same platform. Look for `approach short` in the log. Clearing 70% there unlocks another try from the normal distance. Only the normal approach can unlock lesson 5. Below 20% on the short approach, the agent reviews lesson 3 with its current weights and optimizer intact.

The trainer saves the model that earned each promotion. Other demotions restore a saved checkpoint when available and discard the batch collected under the replaced policy. If lesson 3 itself regresses, the trainer prefers the last model that passed it.

After two consecutive full-stage scores below the historical best, the trainer runs the saved model on the same 20 layouts as the current one. It restores the saved weights, critic and optimizer only if the saved model clears more layouts. Episode counters keep advancing.

### Measuring transfer

The log records sampled lesson outcomes separately from full validation. For example, `lesson 0/9 focus 5/7 original 0/1 next 0` means five near-exit successes, one failed original attempt and no promotion yet. Validation uses fresh, unmodified full levels every five updates. A stage qualifies at 18/20. The final test requires at least 90/100 on every stage. Qualification carries forward from the source run, but the joint test always checks all six again.

```powershell
python -m trust_issues --rl --rl-dir rl_runs/curriculum --level 6
```

## PPO fine-tuning

### Full network

Install the optional training dependencies with `python -m pip install -e ".[training]"`. The game can play exported policies without PyTorch. For a bounded trial run:

```powershell
python -m trust_issues.ppo --full-network --rounds 1 --output rl_runs/full-demo
```

For continuous training from the best saved readout-only checkpoints:

```powershell
python -m trust_issues.ppo --full-network --warm-start rl_runs/ppo/best --output rl_runs/full_ppo --until-target
```

The laptop run uses an immutable copy of the starting models in `rl_runs/full_source`. Each policy keeps its original action scores, landing offsets and available critic weights. Adam starts fresh for the enlarged parameter set. The full trainer saves its optimizer moments as numeric JSON and restores them on resume. Use a different folder for each mode.

The game samples actions with the same standalone policy as before. During updates PyTorch recomputes activations from the raw observation, landing height and action mask. Gradients reach both hidden branches, action outputs, climbing offsets where present and the critic. Adam rates are 0.0003 for the policy and 0.003 for the value readout. The loss includes smooth L1 value loss weighted by 0.1 and an entropy bonus weighted by 0.005. Global gradient norm is capped at 0.5.

All six policies train before their first 20-attempt validation. Further validation runs every five updates for each unfinished stage. Training seed ranges start at 5,000,000 plus 10,000 times the level number. Validation and final tests use fresh ranges starting at 6,000,000. The 18/20 qualification and 90/100 per-stage joint test are unchanged. The log reports seconds per batch and validation. These describe throughput, not a guarantee of eventual success.

### Readout-only baseline

```powershell
python -m trust_issues.ppo --warm-start rl_runs/vision --output rl_runs/ppo --until-target
```

The source needs six standalone stage files. Omit the source argument to use bundled weights. The laptop run started from a frozen local snapshot in `rl_runs/ppo_source`. Use a fresh output folder per experiment and a single writer per folder. For a bounded run replace `--until-target` with `--rounds 1`. Checkpoints include the critic and both Adam optimizers. On resume the saved stage weights take precedence over the source.

**Actor.** The original and expanded hidden layers stay frozen. PPO updates both action readouts and, on the climbs, the landing-height offsets. The critic is a separate linear prediction over the same hidden activations and height indicators. It starts at zero. The trainer samples legal actions at temperature 0.5. Normal gameplay and tests choose the highest available score.

**One update.** Eight new episodes supply the old action probabilities, rewards and values. A decision lasts up to eight ticks, with earlier interrupts for alerts. Each tick costs 0.001. New maximum progress earns its increase divided by 600, using supported landing progress on stages 4 and 6 and horizontal distance elsewhere. A clear earns 8, death or timeout costs 1. GAE uses gamma 0.99 and lambda 0.95 per decision. PPO-Clip uses normalized advantages, a 0.2 clip range and four shuffled epochs of up to 64 decisions per minibatch. The actor and critic use Adam with rates 0.0005 and 0.003, respectively. Gradients are calculated directly in Python.

**Measuring success.** Stages 4 and 6 start training immediately. The other four first test their starting policies. Each stage trains on its own 10,000-seed cycle beginning at 3,000,000 plus 10,000 times its level number. Validation starts at 4,000,000 and uses new seeds every time. Every five updates, 18 clears in 20 validation attempts qualify a stage to wait for the joint test. All six must clear at least 90 of the same 100 new layouts per stage in that test. Failed stages resume training. The process can run indefinitely.

Check `progress.json` for validation and joint test results. The `sampled` log lines describe exploratory training only. The `best` folder keeps the highest validation count seen per stage. Comparing different small validation samples can be noisy. Keep a separate set of seeds for independent comparisons.

## Expanded controller

```powershell
python -m trust_issues.league --expanded --output rl_runs/vision --batch 4 --until-target
```

Start from the bundled policies or append `--warm-start rl_runs/search` to start from another standalone run. The laptop run uses `rl_runs/prevision`, a frozen copy of the earlier local trainer. That starting point differs from the bundled weights. Restart with the same arguments to resume. Keep one writer per directory. For a bounded run replace `--until-target` with `--rounds 1`.

### What the model sees

The original 12-unit policy keeps its inputs and weights. A new network with 32 and 16 tanh units adds seven corrections to its action scores. Initial output weights are zero so the first decisions match the parent. Mutations adjust the new layers and climbing offsets. The jump and dash masks still apply.

| Signals | Count | What they measure |
| --- | ---: | --- |
| Player and goal | 8 | Relative portal position, motion, gravity, contact and timers |
| Solid geometry | 44 | Eleven columns from −240 to +240 pixels at four heights |
| Nearest alerts | 8 | Spike and moving or unstable surface in the action coordinate frame |
| Spikes on either side | 6 | Presence, edge proximity and active state for each side |
| Heading | 1 | Sign of the controller’s forward axis |

Stages 4 and 6 keep a fixed forward axis from spawn toward the exit. Both sides remain visible when the player doubles back. The network receives no future trap schedules.

### What earns points

On stages 4 and 6, three consecutive grounded ticks in the same 40-pixel height band establish a landing. One band earns 340 points. Horizontal movement away from the first supported position in a band earns at most 300. Only the best score counts. Repeated jumps cannot accumulate points. Failed runs are capped at 4,000 before penalties. Portal entry earns 5,000 minus the tick index. Clear count outranks reward.

### Where the data comes from

The CPU generates episodes on demand. Each stage has 625 batches of 16 seeds plus four retained practice seeds, prioritizing previous clears. The pool contains 60,000 stage/seed pairs. This measures capacity, not completed episodes or distinct maps. At a batch boundary after 24 candidates, or after failed validation, the trainer rotates the 16 seeds.

Training uses 20 layouts per batch. A candidate with at least 18 clears qualifies for 20 fresh validation attempts. Validation starts at seed 2,000,000. All six must validate at 18/20 before the joint test of 100 fresh attempts per stage. Each needs 90 clears. Failed stages resume search. See `progress.json` for results. The search can run indefinitely.

### Inspect a saved model

Wait until the requested stage files exist. Use separate seeds for diagnostics and change them after tuning.

```powershell
python -m trust_issues.diagnose --directory rl_runs/vision --levels 4 6 --seed 700000 --runs 20
python -m trust_issues --level 6 --rl --rl-dir rl_runs/vision
```

## Standalone reinforcement learning

The remaining experiments predate the expanded controller.

Use `--rl` to play with a stage-specific neural policy. This mode constructs no
BotPlayer or MotionPlanner. The trap director still checks layout solvability for
the game, but those paths are never supplied to the RL controller.

```powershell
$env:PYTHONPATH = "src"
python -m trust_issues --rl --level 3
python -m trust_issues.train_rl --evaluate-only --eval-seed 50000 --eval-runs 5

# Train separately from the bundled checkpoints, using the real game headlessly
python -m trust_issues.train_rl --levels 1 2 3 5 --trials 40
python -m trust_issues.train_rl --levels 4 6 --practice 1000 --trials 70 --seed 31000
python -m trust_issues --rl --rl-dir rl_runs --level 1

# Continue search from saved weights into a different directory
python -m trust_issues.train_rl --warm-start rl_runs --output rl_runs/next --levels 1 --seed 41000
```

Training uses **evolutionary policy search**, a gradient-free reinforcement
learning method. Each candidate network controls the player through an episode.
Better returns select parents for the next weight mutations. New runs start with
random weights and action biases favoring forward movement. Training uses no
demonstrations. Training and evaluation use temporary in-memory game saves.

The policy shares the observation encoder and seven action definitions with the
imitation experiment. It uses 37 features, a bias, 12 tanh units and seven scores.
It chooses controls every eight ticks or sooner on trap warnings and gravity
changes. Jump and dash are masked during cooldown. The control direction is
relative to the portal. For the climbing stages it uses the starting orientation
and learned score offsets indexed by the height of the last landing.

Progress and higher landings earn reward. Death and stalling incur penalties.
Reaching the portal earns 5000 minus elapsed ticks. On 4 and 6, practice first
uses the actual player physics on bare platforms, then training switches to the
full trap director. Practice results are excluded from evaluation. Evaluation
counts first-attempt portal entries within 360 ticks on ordinary stages or
720 on climbing stages. Use new seeds for comparisons after tuning.

### First standalone benchmark

The bundled checkpoints cleared **14 of 30** first attempts with all trap agents
active. The five seeds per stage were 50000–50004 in that order. Each attempt
started with fresh game memory. These results are individual stage attempts,
not a campaign completion rate.

| Stage | Clears | Ticks until first clear, death or timeout |
| --- | --- | --- |
| 1 | 1/5 | 170, 92, 192, 167, 310 |
| 2 | 4/5 | 276, 124, 270, 204, 218 |
| 3 | 5/5 | 184, 192, 195, 170, 190 |
| 4 | 0/5 | 137, 112, 152, 515, 100 |
| 5 | 4/5 | 50, 246, 227, 228, 231 |
| 6 | 0/5 | 140, 720, 132, 132, 132 |

Stages 4 and 6 each reached the portal in bare-platform practice. The policies
still need work on lower-tier traps and recovery during the climb. The original
and hybrid bots remain available independently.

## Experimental neural runner

Run these from the repo root with the game environment active. Training uses the CPU,
the existing physics engine and temporary in-memory saves. No GPU or ML package is required.

```powershell
$env:PYTHONPATH = "src"
python -m trust_issues --level 1 --hybrid
python -m trust_issues.train --evaluate-only --eval-runs 5 --eval-seed 20000
# Retrain and replace src/trust_issues/ai/runner.json
python -m trust_issues.train --runs 8 --epochs 40 --eval-runs 5
```

The optional hybrid uses a neural network to rank candidate moves on stages 1–3.
It still simulates collisions before acting. A change in trap warnings invalidates
queued moves, and the planner excludes crumbling floors from predicted landings.
Stages 4–6 use the original planner, as does the standard `--bot` option.
The planner has access to game state, including visible spike objects before activation.
There is no guarantee against hazards appearing after a jump.

The checkpoint learned by behavioral cloning from 501 decisions in successful
planner runs on stages 1–3 (seeds 0–7 per stage). Its 37 input features describe
movement, the portal, local geometry, spikes and moving or warning surfaces.
It has 20 tanh hidden units and seven action scores. Training uses cross-entropy
and stochastic gradient descent. The network-only evaluation holds movement for up
to nine ticks and rechecks alerts. Training never reads or writes player progress.

### First evaluation

Each entry counts first-attempt clears within 420 ticks at 60 Hz. Each controller
saw the same five seeds per stage (20000–20004), after development on 10000–10003.

| Controller | Stage 1 | Stage 2 | Stage 3 | Total |
| --- | --- | --- | --- | --- |
| Original planner | 5/5 | 5/5 | 5/5 | 15/15 |
| Network alone | 1/5 | 1/5 | 0/5 | 2/15 |
| Planner with warning handling | 4/5 | 5/5 | 5/5 | 14/15 |
| Hybrid | 5/5 | 5/5 | 5/5 | 15/15 |

This small sample shows no clear advantage over the original planner. Use new
evaluation seeds for further experiments. Each output pair reports success and ticks.

## Resumable standalone RL training

Run from an environment with the game installed or with `PYTHONPATH=src`.

```sh
python -m trust_issues.league --until-target --batch 8
```

This CPU job can run indefinitely. Stop with Ctrl+C and repeat the command to resume.
For a bounded experiment replace `--until-target` with `--rounds 1`. Use one writer per
output folder. The default folder is `rl_runs/search`. Its stage files store the current
weights and scores. The bundled models remain unchanged.

Each stage starts with its own network. Candidates compete on the same ten training
layouts with first-attempt clears ranked ahead of reward. The trainer tries previous
failures first and stops evaluating a candidate when even winning every remaining
episode cannot match the incumbent. It reuses a seeded episode only if every action
matches. This requires deterministic physics and trap decisions. The layout checker
still enforces reachability for traps. The network receives no path or planner actions.

At nine clears, the candidate gets 20 fresh validation layouts. A score below 18
triggers a new training set. When all six qualify, the trainer tests each on the
same 100 fresh seeds without replay. Every stage needs at least 90 wins. Failed
stages resume training and the next test uses new seeds. See `progress.json` for
validation results, the last complete test and the completion flag. These rates
measure trap variation on the six existing maps, not transfer to new maps.
