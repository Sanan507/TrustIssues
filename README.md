# TrustIssues

A 2D ragebait platformer for CS-272 (Artificial Intelligence). Instead of static, memorized traps, the level environment (collapsible and sliding floors, slamming walls, directional spikes, moving platforms, sawblades, stairs, and the exit door) reacts to player behavior through coordinated AI agents while keeping every level solvable.

## Documentation

- [Roadmap](docs/ROADMAP.md): Phased development plan and test gates.
- [Architecture](docs/ARCHITECTURE.md): Code layout, tick pipeline, object types, and physics numbers.
- [Contributing](docs/CONTRIBUTING.md): Setup steps, branch rules, and test workflow.

## Setup

Requires Python 3.12 or newer (tested on Python 3.14).

```powershell
python -m pip install -r requirements.txt
python -m pip install -e .
```

## Run and Test

```powershell
# Run the test suite
python -m pytest -v

# Run a headless bot simulation (no window)
python -m ai2dgame.main --headless

# Play the game
python -m ai2dgame.main
```

## Controls

- Move: `A` / `D` or `Left` / `Right`
- Jump (hold for higher jump): `Space` / `W` / `Up`
- Toggle AI Debug Overlay: `F1`
- Respawn at checkpoint: `R`
- Restart current level: `Shift + R`
