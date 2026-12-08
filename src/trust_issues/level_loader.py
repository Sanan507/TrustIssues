"""Level JSON loader for Trust-Issues."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .assets import project_root


def load_level_data(level_number: int, levels_dir: Path | None = None) -> dict[str, Any]:
    """Load `levels/level_<N>.json` and return its parsed dictionary."""
    base = levels_dir or (project_root() / "levels")
    path = base / f"level_{level_number}.json"
    return json.loads(path.read_text(encoding="utf-8"))
