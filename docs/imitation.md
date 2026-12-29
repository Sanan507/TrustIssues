# Climb imitation

Run `Run_Student_Demo.cmd` for a random, unsaved student attempt. The launcher
selects the current checkpoint when a level starts. Use `Check_Student.cmd` to
see the validation and independent test counts. `Run_Planner_Demo.cmd` runs
the original teacher separately.

The physics planner demonstrates successful climbs. The training process also
lets the student drive for several frames and records short teacher corrections
from those states. This is a DAgger-style intervention schedule. Only teacher
actions are labels. The student sees player state, movement timers, portal and
nearby visible obstacles. It receives neither the seed nor a future trap plan.

The selected network is a recurrent radial basis classifier. Each labeled
example supplies a center and a one-hot output connection. Gaussian activation
weights the votes. Recurrence favors the next center within the same motion.
This model stores many examples and uses substantially more memory than the
alternative dense network trained by backpropagation. The dense network
predicts short action chunks. Neither student runs motion search.

## Verification and resume

Each trial ends on the first portal clear, death or 720 ticks. Mixed teacher
and student collection episodes never count as test wins. The cycle compares
candidate and incumbent on the same 24 validation seeds. A higher clear count
selects the candidate. The initial model and selected candidates with at least
20 validation clears receive a separate 100-layout test. Only 90 or more
first-attempt clears on that test qualify. A validation improvement can be
selected before it earns a verified test score.

Keep the local dataset, checkpoints and per-stage progress JSON together under
`rl_runs/imitation`. They are ignored by Git. One writer per stage is required.
To resume an inactive cycle from the project root in PowerShell, run the
following command for the chosen level.

```powershell
$env:PYTHONPATH = "src"
$env:OPENBLAS_NUM_THREADS = "1"
.venv\game\Scripts\python.exe -m trust_issues.imitation_cycle --level 4 --minutes 100
```

Use level 6 for the mirrored climb. Progress is saved in batches of five
evaluation runs and ten training episodes. A stopped batch may be repeated.
