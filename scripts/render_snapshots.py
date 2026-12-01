"""Render offscreen PNG snapshots of TrustIssues screens and levels for visual inspection."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from ai2dgame.config import DT, SCREEN_HEIGHT, SCREEN_WIDTH
from ai2dgame.engine import FloorPhase, HazardPhase, PlayerInput, discover_levels, load_level, step_world
from ai2dgame.ui import GameFlowController, LevelCardMeta, PygameRenderer, ScreenMode


def render_all(out_dir: Path) -> list[Path]:
    """Render title, level select, and gameplay snapshots for all discovered levels."""
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    out_dir.mkdir(parents=True, exist_ok=True)

    levels_dir = Path(__file__).resolve().parents[1] / "levels"
    levels = discover_levels(levels_dir)
    cards = [
        LevelCardMeta(
            path=p,
            name=str(json.loads(p.read_text(encoding="utf-8"))["name"]),
            subtitle=str(json.loads(p.read_text(encoding="utf-8")).get("subtitle", "")),
            theme=str(json.loads(p.read_text(encoding="utf-8")).get("theme", "amber_crypt")),
        )
        for p in levels
    ]

    flow = GameFlowController(levels=levels)
    renderer = PygameRenderer(SCREEN_WIDTH, SCREEN_HEIGHT, headless_surface=True)
    saved: list[Path] = []

    try:
        world0 = load_level(levels[0])

        # Title screen
        flow.mode = ScreenMode.TITLE
        renderer.draw(world0, dt=DT, flow=flow, level_cards=cards)
        title_path = out_dir / "01_title.png"
        renderer.pygame.image.save(renderer.screen, str(title_path))
        saved.append(title_path)

        # Level select screen
        flow.mode = ScreenMode.LEVEL_SELECT
        renderer.draw(world0, dt=DT, flow=flow, level_cards=cards)
        select_path = out_dir / "02_level_select.png"
        renderer.pygame.image.save(renderer.screen, str(select_path))
        saved.append(select_path)

        # Each campaign level mid-run with active hazards
        flow.mode = ScreenMode.PLAYING
        for idx, level_path in enumerate(levels):
            world = load_level(level_path)
            flow.active_index = idx
            if world.spikes:
                world.spikes[0].phase = HazardPhase.ACTIVE
            if world.walls:
                world.walls[0].phase = HazardPhase.WARNING
                world.walls[0].target_offset_y = world.walls[0].max_offset_y
            if world.floors:
                world.floors[0].phase = FloorPhase.WARNING
            for _ in range(25):
                step_world(world, PlayerInput(move_dir=1, jump_pressed=False, jump_held=False), DT)
            step_world(world, PlayerInput(move_dir=1, jump_pressed=True, jump_held=True), DT)
            for _ in range(10):
                step_world(world, PlayerInput(move_dir=1, jump_pressed=False, jump_held=True), DT)

            renderer.reset_visuals()
            renderer.draw(world, dt=DT, flow=flow, level_cards=cards)
            out_path = out_dir / f"level_{idx + 1:02d}.png"
            renderer.pygame.image.save(renderer.screen, str(out_path))
            saved.append(out_path)
    finally:
        renderer.close()

    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="Render UI and level PNG snapshots.")
    parser.add_argument("--out", type=Path, default=Path("snapshots"), help="Output directory")
    args = parser.parse_args()
    paths = render_all(args.out)
    for p in paths:
        print(f"Saved {p}")


if __name__ == "__main__":
    main()
