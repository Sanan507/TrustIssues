# Climbing stages 4 and 6

## Current training

Keep the demo frozen in `rl_runs/skills`. To start a separate experiment, copy
stage4.json and stage6.json from that folder into a new directory. Resume a
previous experiment by reusing its directory. Run only one writer per directory.

```powershell
$env:PYTHONPATH = "src"
.venv\game\Scripts\python.exe -m trust_issues.tune_climbs --directory rl_runs/climb_v3/trial --rounds 1 --workers 4
```

Stage 4 uses feedback from the player's velocity, available dash, ledges and
visible spikes. Stage 6 can also use the saved neural skill selector. When
starting from the original Stage 6 checkpoint, fit this choice on 20 paired
layouts using the stair height and the return platform. Keep the old policy on ties.
No neural weights change. Each round tests one timing adjustment per stage on
eight paired random starts. Full clears rank first. Progress and speed break
training ties. Check changed candidates against the selected checkpoint on
20 new paired layouts. Only more clears can replace a checkpoint in the
experiment directory. Inspect its search/round-*.json records and use an
independent comparison before updating the demo. Each attempt starts at spawn,
uses the normal traps and ends on death, portal entry or 720 ticks.

## Archived skill bandit

The following describes older checkpoints only. The old trainer stops if
it detects a feedback controller in the demo folder.

Run from the project directory in PowerShell. Use one writer for the skills folder.
The command resumes the local training state. Stop the existing trainer before restarting.

```powershell
$env:PYTHONPATH = "src"
.venv\game\Scripts\python.exe -m trust_issues.skill_train
```

The controller learns to select skills at landings. Its contextual bandit uses
the starting geometry and current climbing section. The neural networks stay
frozen. Some options use hand-tuned jump and dash rules for these two maps.
The policy sees no layout seed or future trap plan. Every training episode
starts at the real spawn, has the normal traps and ends after at most 720 ticks.

Each rollout earns 0.6 for advancing to a higher section and 0.4 for clearing
the level. Only the first visit to a section and skill pair is credited per
episode. Training explores alternatives. Evaluation uses the highest estimated
reward. Each stage has its own statistics and checkpoints.

## Testing on random layouts

Options 3 and 4 in Run_RL_Demo.cmd use the currently selected stage files
under rl_runs/skills. Options 1 and 2 use selected successful examples from
the earlier neural models. Do not count these examples toward random accuracy.

The trainer compares the incumbent and candidate on the same 20 fresh seeds
every six rounds, beginning at round two. It replaces the incumbent only for
a higher full-clear count. The latest counts and paired outcomes are in
rl_runs/skills/progress.json. Each pair lists the incumbent first. A selection
win is provisional. Once both stages reach 18/20, the trainer checks them on
100 fresh layouts each. The final target is 90/100 on each climb. The other
four stages are unchanged and are outside this evaluation.

For an independent check on a separate seed range, choose a fresh starting
seed between 950000000 and 990000000 each time.

```powershell
$env:PYTHONPATH = "src"
.venv\game\Scripts\python.exe -m trust_issues.diagnose --directory rl_runs/skills --levels 4 6 --seed 962000000 --runs 20
```

Keep the local rl_runs folder with the demo. It contains the prior models
used to initialize training and the selected checkpoints. It is ignored by Git.
