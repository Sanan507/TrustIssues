"""Phase 1 Test Gate: camera, corner correction, sliding floors, fake blocks, and multi-level campaign."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from ai2dgame.config import DT, MIN_TELEGRAPH_SECONDS, SCREEN_WIDTH
from ai2dgame.coordinator import FairnessCoordinator
from ai2dgame.engine import (
    ActionProposal,
    FloorPhase,
    PlayerInput,
    Rect,
    discover_levels,
    load_level,
    step_world,
)
from ai2dgame.main import run_headless


class Phase1EngineGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.levels_dir = Path(__file__).resolve().parents[1] / "levels"
        self.level2_path = self.levels_dir / "level_02_shifting_halls.json"

    def test_camera_tracks_player_and_clamps_to_world(self) -> None:
        world = load_level(self.level2_path)
        self.assertEqual(world.width, 1600)
        self.assertEqual(world.camera.x, 0.0)

        # Move player well past half viewport width -> camera scrolls smoothly
        world.player.rect.x = 1200.0
        for _ in range(40):
            step_world(world, PlayerInput(move_dir=1), DT)

        max_cam_x = float(world.width - SCREEN_WIDTH)
        self.assertGreater(world.camera.x, 200.0)
        self.assertLessEqual(world.camera.x, max_cam_x)

    def test_corner_correction_nudges_around_ceiling_edge(self) -> None:
        world = load_level(self.level2_path)
        # Place a static ceiling block directly above, clipping only 4px of player's right side
        ceiling = Rect(x=120.0, y=380.0, width=80.0, height=24.0)
        world.static_solids.append(ceiling)

        world.player.rect.x = ceiling.x - world.player.rect.width + 4.0
        world.player.rect.y = ceiling.bottom + 2.0
        world.player.vy = -300.0
        world.player.on_ground = False

        step_world(world, PlayerInput(jump_held=True), DT)
        # Corner correction should nudge player left clear of ceiling and preserve upward velocity
        self.assertLessEqual(world.player.rect.right, ceiling.x)
        self.assertLess(world.player.vy, -200.0)

    def test_sliding_floor_slides_and_recovers(self) -> None:
        world = load_level(self.level2_path)
        coordinator = FairnessCoordinator()
        slide_floor = world.floors[0]
        base_x = slide_floor.base_rect.x

        proposal = ActionProposal(
            agent_name="wall_ga",
            target_id=slide_floor.entity_id,
            action_type="collapse_floor",
            disruption_score=0.8,
            telegraph_seconds=MIN_TELEGRAPH_SECONDS,
        )
        applied = coordinator.arbitrate_and_apply(world, [proposal])
        self.assertEqual(len(applied), 1)
        self.assertEqual(slide_floor.phase, FloorPhase.WARNING)

        # Advance past telegraph + sliding duration
        for _ in range(int((MIN_TELEGRAPH_SECONDS + 0.4) / DT)):
            step_world(world, PlayerInput(), DT)
        self.assertEqual(slide_floor.phase, FloorPhase.OPEN)
        self.assertLess(slide_floor.rect.x, base_x)

        # Advance past recover_seconds so floor returns toward base_x
        for _ in range(int((slide_floor.recover_seconds + 0.6) / DT)):
            step_world(world, PlayerInput(), DT)
        self.assertEqual(slide_floor.phase, FloorPhase.SOLID)
        self.assertEqual(slide_floor.rect.x, base_x)

    def test_fake_blocks_hidden_and_passable(self) -> None:
        world = load_level(self.level2_path)
        hidden = next(fb for fb in world.fake_blocks if fb.kind == "hidden")
        passable = next(fb for fb in world.fake_blocks if fb.kind == "passable")

        # Upward jump into hidden block reveals it and stops upward motion
        world.player.rect.x = hidden.rect.x
        world.player.rect.y = hidden.rect.bottom + 2.0
        world.player.vy = -320.0
        step_world(world, PlayerInput(jump_held=True), DT)
        self.assertTrue(hidden.revealed)
        self.assertEqual(world.player.vy, 0.0)

        # Passable block reveals on touch without blocking downward fall
        world.player.rect.x = passable.rect.x + 4.0
        world.player.rect.y = passable.rect.y - world.player.rect.height + 2.0
        world.player.vy = 180.0
        step_world(world, PlayerInput(), DT)
        self.assertTrue(passable.revealed)
        self.assertGreater(world.player.rect.bottom, passable.rect.y)

    def test_discover_levels_and_run_all_headless(self) -> None:
        levels = discover_levels(self.levels_dir)
        self.assertGreaterEqual(len(levels), 2)
        for level_path in levels:
            summary = run_headless(level_path, ticks=240)
            self.assertGreater(summary["elapsed_time"], 0.0)

    def test_invalid_level_schema_raises_validation_error(self) -> None:
        bad_data = {"name": "Broken", "width": -100, "height": 600}
        with tempfile.TemporaryDirectory() as tmp:
            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text(json.dumps(bad_data), encoding="utf-8")
            with self.assertRaises(ValidationError):
                load_level(bad_path)


if __name__ == "__main__":
    unittest.main()
