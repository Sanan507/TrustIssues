# TrustIssues — AI-Powered 2D Ragebait Game

CS-272 (Artificial Intelligence) semester project: a *Level Devil*-inspired 2D ragebait platformer where the environment itself—collapsible floors, slamming walls, directional spikes, moving platforms, sawblades, stairs, and even the exit door—adapts to deceive the player while remaining provably fair and solvable.

## Documentation

- [ROADMAP.md](./ROADMAP.md) — Test-gated Phases 1–5 development plan and acceptance gates
- [ARCHITECTURE.md](./ARCHITECTURE.md) — System pipeline, object-affordance catalog, physics specs, and extension guide
- [CONTRIBUTING.md](./CONTRIBUTING.md) — Collaborator setup, workflows, and testing guidelines
- [PROPOSAL.md](./PROPOSAL.md) — Finalized CS-272 project proposal

## Quick Start

```powershell
python -m pip install -r requirements.txt
python -m pip install -e .

# Run test suite
python -m pytest -v

# Run headless bot smoke simulation
python -m ai2dgame.main --headless

# Play interactive game
python -m ai2dgame.main
```

### Controls
- **Move:** `A` / `D` or `Left` / `Right`
- **Jump (hold for higher jump):** `Space` / `W` / `Up`
- **Toggle AI Debug Overlay:** `F1`
- **Reset Run:** `R`
- **Full Level Restart:** `Shift + R`
