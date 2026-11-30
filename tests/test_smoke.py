"""Tests for Level Devil physics feel, Pydantic level schema, agents, and fairness checks."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ai2dgame.agents import ThompsonSamplingSpikeAgent
from ai2dgame.config import DT, MIN_TELEGRAPH_SECONDS, RESPAWN_DELAY_SECONDS
from ai2dgame.coordinator import FairnessCoordinator
from ai2dgame.engine import (
    ActionProposal,
    FloorPhase,
    HazardPhase,
    PlayerInput,
    load_level,
    step_world,
)
from ai2dgame.main import run_headless


class EngineAndFairnessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.level_path = Path(__file__).resolve().parents[1] / "levels" / "level_01_intro.json"

    def test_level_loads_all_affordance_objects(self) -> None:
        world = load_level(self.level_path)
        self.assertGreaterEqual(len(world.static_solids), 4)
        self.assertEqual(len(world.floors), 1)
        self.assertEqual(len(world.walls), 1)
        self.assertEqual(len(world.spikes), 2)
        self.assertEqual(len(world.platforms), 1)
        self.assertEqual(len(world.stairs), 2)
        self.assertEqual(len(world.saws), 1)
        self.assertEqual(len(world.checkpoints), 1)
        self.assertEqual(len(world.goal.alt_anchors), 1)

    def test_physics_smooth_run_and_variable_jump(self) -> None:
        world = load_level(self.level_path)
        start_x = world.player.rect.x
        for _ in range(20):
            step_world(world, PlayerInput(move_dir=1), DT)
        self.assertGreater(world.player.rect.x, start_x)
        self.assertTrue(world.player.on_ground)

        # Jump and hold briefly, then cut jump early
        step_world(world, PlayerInput(move_dir=1, jump_pressed=True, jump_held=True), DT)
        vy_full = world.player.vy
        self.assertLess(vy_full, -400.0)
        step_world(world, PlayerInput(move_dir=1, jump_pressed=False, jump_held=False), DT)
        self.assertGreater(world.player.vy, vy_full * 0.65)

    def test_coyote_time_allows_late_ledge_jump(self) -> None:
        world = load_level(self.level_path)
        # Set player grounded then step slightly off ledge
        step_world(world, PlayerInput(move_dir=0), DT)
        self.assertTrue(world.player.on_ground)
        world.player.on_ground = False
        world.player.coyote_timer = 0.08
        step_world(world, PlayerInput(move_dir=1, jump_pressed=True, jump_held=True), DT)
        self.assertLess(world.player.vy, -400.0)

    def test_collapsible_floor_lifecycle_and_respawn(self) -> None:
        world = load_level(self.level_path)
        coordinator = FairnessCoordinator()
        proposal = ActionProposal(
            agent_name="wall_ga",
            target_id="floor_drop_1",
            action_type="collapse_floor",
            disruption_score=0.8,
            telegraph_seconds=MIN_TELEGRAPH_SECONDS,
        )
        applied = coordinator.arbitrate_and_apply(world, [proposal])
        self.assertEqual(len(applied), 1)
        self.assertEqual(world.floors[0].phase, FloorPhase.WARNING)

        # Advance past telegraph window -> floor opens
        for _ in range(int(MIN_TELEGRAPH_SECONDS / DT) + 2):
            step_world(world, PlayerInput(), DT)
        self.assertEqual(world.floors[0].phase, FloorPhase.OPEN)

        # Verify pit fall triggers death and auto-respawns after RESPAWN_DELAY_SECONDS
        world.player.rect.x = world.floors[0].base_rect.x + 20
        world.player.rect.y = world.height + 70
        step_world(world, PlayerInput(), DT)
        self.assertFalse(world.player.alive)
        self.assertEqual(world.deaths, 1)

        for _ in range(int(RESPAWN_DELAY_SECONDS / DT) + 2):
            step_world(world, PlayerInput(), DT)
        self.assertTrue(world.player.alive)
        self.assertEqual(world.floors[0].phase, FloorPhase.SOLID)

    def test_fairness_rejects_bad_telegraph_close_spike_and_invalid_door(self) -> None:
        world = load_level(self.level_path)
        coordinator = FairnessCoordinator()

        bad_telegraph = ActionProposal(
            agent_name="spike_ts",
            target_id="spike_floor_1",
            action_type="trigger_spike",
            disruption_score=0.9,
            telegraph_seconds=0.05,
        )
        self.assertEqual(coordinator.arbitrate_and_apply(world, [bad_telegraph]), [])
        self.assertEqual(world.spikes[0].phase, HazardPhase.IDLE)

        world.player.rect.x = world.spikes[0].rect.x
        world.player.rect.y = world.spikes[0].rect.y - world.player.rect.height
        too_close = ActionProposal(
            agent_name="spike_ts",
            target_id="spike_floor_1",
            action_type="trigger_spike",
            disruption_score=0.9,
            telegraph_seconds=MIN_TELEGRAPH_SECONDS,
        )
        self.assertEqual(coordinator.arbitrate_and_apply(world, [too_close]), [])

        bad_door = ActionProposal(
            agent_name="stair_mcts",
            target_id="goal_door",
            action_type="bait_door",
            payload={"anchor_idx": 99},
            disruption_score=0.9,
            telegraph_seconds=MIN_TELEGRAPH_SECONDS,
        )
        self.assertEqual(coordinator.arbitrate_and_apply(world, [bad_door]), [])

    def test_thompson_sampling_updates_posteriors(self) -> None:
        agent = ThompsonSamplingSpikeAgent()
        arm = agent.select_arm("spike_floor_1")
        alpha_before = agent.arms[arm].alpha
        agent.record_outcome("spike_floor_1", caught_player=True)
        self.assertEqual(agent.arms[arm].alpha, alpha_before + 1.0)

    def test_headless_simulation_runs(self) -> None:
        summary = run_headless(self.level_path, ticks=180)
        self.assertEqual(summary["level"], "Level 01 - Trust Nothing")
        self.assertGreater(summary["elapsed_time"], 0.0)


if __name__ == "__main__":
    unittest.main()
