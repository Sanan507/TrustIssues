"""Tests for pre-Phase 2 architecture: non-mutating planning clones, GameSession, and agent hooks."""

from __future__ import annotations

import unittest
from pathlib import Path

from ai2dgame.agents import KalmanFuzzyPlatformAgent, ThompsonSamplingSpikeAgent
from ai2dgame.config import DT, MIN_TELEGRAPH_SECONDS
from ai2dgame.coordinator import FairnessCoordinator
from ai2dgame.engine import (
    ActionProposal,
    HazardPhase,
    PlayerInput,
    load_level,
)
from ai2dgame.session import GameSession


class PrePhase2ArchitectureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.level1_path = Path(__file__).resolve().parents[1] / "levels" / "level_01_intro.json"

    def test_clone_for_planning_isolates_mutable_state_and_shares_statics(self) -> None:
        world = load_level(self.level1_path)
        clone = world.clone_for_planning()

        # Immutable terrain references are shared for speed
        self.assertIs(clone.static_solids, world.static_solids)
        self.assertIs(clone.taunts, world.taunts)

        # Mutating clone entities does not affect live world
        clone.player.rect.x = 777.0
        clone.walls[0].rect.y = 123.0
        clone.stairs[0].extended = False
        clone.goal.rect.x = 10.0

        self.assertNotEqual(world.player.rect.x, 777.0)
        self.assertNotEqual(world.walls[0].rect.y, 123.0)
        self.assertTrue(world.stairs[0].extended)
        self.assertNotEqual(world.goal.rect.x, 10.0)

    def test_fairness_rejection_leaves_live_world_untouched(self) -> None:
        world = load_level(self.level1_path)
        coordinator = FairnessCoordinator()

        # Point alternate goal anchor directly inside a static solid so verify_feasible_path rejects it
        solid = world.static_solids[0]
        world.goal.alt_anchors = [(solid.x + 4.0, solid.y + 4.0)]
        prev_goal_x, prev_goal_y = world.goal.rect.x, world.goal.rect.y

        bad_door = ActionProposal(
            agent_name="stair_mcts",
            target_id="goal_door",
            action_type="bait_door",
            payload={"anchor_idx": 0},
            disruption_score=0.9,
            telegraph_seconds=MIN_TELEGRAPH_SECONDS,
        )
        applied = coordinator.arbitrate_and_apply(world, [bad_door])
        self.assertEqual(applied, [])
        self.assertEqual((world.goal.rect.x, world.goal.rect.y), (prev_goal_x, prev_goal_y))
        self.assertIsNone(world.goal.pending_anchor_idx)

    def test_game_session_dispatches_telegraph_thompson_feedback_and_kalman_reset(self) -> None:
        world = load_level(self.level1_path)
        spike_agent = ThompsonSamplingSpikeAgent()
        platform_agent = KalmanFuzzyPlatformAgent()
        session = GameSession(world=world, agents=(spike_agent, platform_agent))

        # Position player near spike_floor_1 (without overlapping margin) so ThompsonSampling triggers
        spike = world.spikes[0]
        world.player.rect.x = spike.rect.x - 65.0
        world.player.rect.y = spike.rect.y - world.player.rect.height
        arm_idx = spike_agent.select_arm(spike.entity_id)
        # Ensure selected arm range covers 65px or force arm 2 (112px) for deterministic test
        spike_agent.active_arm_by_spike[spike.entity_id] = 2
        arm_idx = 2
        alpha_start = spike_agent.arms[arm_idx].alpha
        beta_start = spike_agent.arms[arm_idx].beta

        # Step 1: telegraph event should be preserved in returned tick events
        events = session.step(PlayerInput(), DT)
        self.assertTrue(any(ev.kind == "telegraph" and ev.detail == "spike" for ev in events))
        self.assertEqual(spike.phase, HazardPhase.WARNING)
        self.assertTrue(platform_agent.tracker.initialized)

        # Walk safely past spike until spike finishes active phase and enters COOLDOWN -> beta += 1
        for _ in range(int((MIN_TELEGRAPH_SECONDS + 0.55) / DT)):
            session.step(PlayerInput(move_dir=-1), DT)
        self.assertEqual(spike_agent.arms[arm_idx].beta, beta_start + 1.0)

        # Now test death feedback + Kalman reset on attempt end
        spike.phase = HazardPhase.IDLE
        spike.cooldown_remaining = 0.0
        spike_agent.active_arm_by_spike[spike.entity_id] = arm_idx
        world.player.rect.x = spike.rect.x - 65.0
        world.player.rect.y = spike.rect.y - world.player.rect.height

        # Trigger warning, then step player onto spike as it activates
        session.step(PlayerInput(), DT)
        world.player.rect.x = spike.rect.x + 4.0
        for _ in range(int((MIN_TELEGRAPH_SECONDS + 0.05) / DT)):
            if not world.player.alive:
                break
            session.step(PlayerInput(), DT)

        self.assertFalse(world.player.alive)
        self.assertEqual(world.player.death_reason, "impaled_by_spike")
        self.assertEqual(spike_agent.arms[arm_idx].alpha, alpha_start + 1.0)
        self.assertFalse(platform_agent.tracker.initialized)


if __name__ == "__main__":
    unittest.main()
