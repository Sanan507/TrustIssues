"""Phase 2 Test Gate: character rendering, UI flow, themes, spike hitboxes, and 5-level campaign."""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from ai2dgame.agents import GeneticWallAgent
from ai2dgame.config import DT, SCREEN_HEIGHT, SCREEN_WIDTH
from ai2dgame.engine import HazardPhase, PlayerInput, discover_levels, load_level, step_world
from ai2dgame.main import run_headless
from ai2dgame.ui import (
    THEMES,
    GameFlowController,
    LevelCardMeta,
    PygameRenderer,
    ScreenMode,
)


class Phase2UIAndLevelsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.levels_dir = Path(__file__).resolve().parents[1] / "levels"
        self.levels = discover_levels(self.levels_dir)

    def test_five_level_campaign_discovers_validates_and_runs_headless(self) -> None:
        self.assertEqual(len(self.levels), 5)
        seen_themes: set[str] = set()
        for level_path in self.levels:
            world = load_level(level_path)
            self.assertIn(world.theme, THEMES)
            seen_themes.add(world.theme)
            summary = run_headless(level_path, ticks=200)
            self.assertGreater(summary["elapsed_time"], 0.0)
        self.assertEqual(len(seen_themes), 5)

    def test_game_flow_controller_transitions_and_wrap(self) -> None:
        flow = GameFlowController(levels=self.levels)
        self.assertEqual(flow.mode, ScreenMode.TITLE)

        flow.open_level_select()
        self.assertEqual(flow.mode, ScreenMode.LEVEL_SELECT)
        flow.move_selection(-1)
        self.assertEqual(flow.selected_index, len(self.levels) - 1)
        flow.move_selection(1)
        self.assertEqual(flow.selected_index, 0)

        idx = flow.select_current_level()
        self.assertEqual(idx, 0)
        self.assertEqual(flow.mode, ScreenMode.PLAYING)

        flow.toggle_pause()
        self.assertEqual(flow.mode, ScreenMode.PAUSED)
        flow.toggle_pause()
        self.assertEqual(flow.mode, ScreenMode.PLAYING)

        # Clearing levels 1..4 enters LEVEL_CLEAR; clearing level 5 enters VICTORY
        for i in range(len(self.levels) - 1):
            next_mode = flow.on_level_cleared(elapsed_time=10.5 + i, deaths=i)
            self.assertEqual(next_mode, ScreenMode.LEVEL_CLEAR)
            next_idx = flow.advance_next_level()
            self.assertEqual(next_idx, i + 1)
            self.assertEqual(flow.mode, ScreenMode.PLAYING)

        final_mode = flow.on_level_cleared(elapsed_time=22.0, deaths=3)
        self.assertEqual(final_mode, ScreenMode.VICTORY)
        self.assertTrue(all(st.cleared for st in flow.stats))

        restarted = flow.restart_campaign()
        self.assertEqual(restarted, 0)
        self.assertEqual(flow.mode, ScreenMode.PLAYING)
        self.assertEqual(flow.total_deaths, 0)

    def test_forgiving_spike_hitbox_ignores_outer_graze_and_kills_core(self) -> None:
        world = load_level(self.levels[0])
        spike = world.spikes[0]
        spike.phase = HazardPhase.ACTIVE
        spike.active_remaining = 1.0

        # Graze top-left 2px corner (within 4px inset) -> player should survive
        world.player.rect.x = spike.rect.x - world.player.rect.width + 2.0
        world.player.rect.y = spike.rect.y - world.player.rect.height + 2.0
        world.player.vy = 0.0
        step_world(world, PlayerInput(), DT)
        self.assertTrue(world.player.alive)

        # Overlap core of spike -> player dies
        world.player.rect.x = spike.rect.x + 8.0
        world.player.rect.y = spike.rect.bottom - world.player.rect.height
        step_world(world, PlayerInput(), DT)
        self.assertFalse(world.player.alive)
        self.assertEqual(world.player.death_reason, "impaled_by_spike")

    def test_genetic_wall_agent_auto_proposes_downward_walls(self) -> None:
        world = load_level(self.levels[2])  # level_03_crusher_foundry
        agent = GeneticWallAgent()
        wall = world.walls[0]
        world.player.rect.x = wall.rect.x - 40.0
        world.player.rect.y = wall.rect.bottom + 30.0
        proposals = agent.propose(world, DT)
        wall_props = [p for p in proposals if p.target_id == wall.entity_id]
        self.assertEqual(len(wall_props), 1)
        self.assertGreater(wall_props[0].payload["offset_y"], 0.0)

    def test_offscreen_renderer_draws_all_levels_and_screens(self) -> None:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        cards = [
            LevelCardMeta(
                path=p,
                name=str(json.loads(p.read_text(encoding="utf-8"))["name"]),
                subtitle=str(json.loads(p.read_text(encoding="utf-8")).get("subtitle", "")),
                theme=str(json.loads(p.read_text(encoding="utf-8")).get("theme", "amber_crypt")),
            )
            for p in self.levels
        ]
        flow = GameFlowController(levels=self.levels)
        renderer = PygameRenderer(SCREEN_WIDTH, SCREEN_HEIGHT, headless_surface=True)
        try:
            for idx, level_path in enumerate(self.levels):
                world = load_level(level_path)
                flow.active_index = idx

                # Exercise idle, running, rising, and falling character poses
                for vx, vy, grounded in ((0.0, 0.0, True), (240.0, 0.0, True), (210.0, -350.0, False), (-180.0, 520.0, False)):
                    world.player.vx = vx
                    world.player.vy = vy
                    world.player.on_ground = grounded
                    world.player.run_cycle += 0.6
                    for mode in (
                        ScreenMode.TITLE,
                        ScreenMode.LEVEL_SELECT,
                        ScreenMode.PLAYING,
                        ScreenMode.PAUSED,
                        ScreenMode.LEVEL_CLEAR,
                        ScreenMode.VICTORY,
                    ):
                        flow.mode = mode
                        renderer.draw(
                            world,
                            dt=DT,
                            predicted_pos=(world.player.rect.center_x + 40.0, world.player.rect.center_y),
                            rejected_reasons=["spike_1: test_reason"],
                            flow=flow,
                            level_cards=cards,
                        )
                renderer.reset_visuals()
        finally:
            renderer.close()


if __name__ == "__main__":
    unittest.main()
