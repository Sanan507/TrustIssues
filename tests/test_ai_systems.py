"""Unit tests for Kalman predictor, Thompson Sampling, Wall GA, Fuzzy Logic, MCTS, and BotPlayer."""

from __future__ import annotations

import random

from trust_issues.ai import AdaptiveAIBrain, BotPlayer, PlayerPredictor
from trust_issues.entities import PlayerExplorer
from trust_issues.math_utils import Vec2


def test_player_predictor_kalman_and_landing_arc() -> None:
    pred = PlayerPredictor()
    solid = {(c, 15) for c in range(32)}
    pred.reset(Vec2(200.0, 500.0))
    for _ in range(5):
        pred.update_and_predict(
            meas_pos=Vec2(220.0, 500.0),
            meas_vel=Vec2(240.0, -320.0),
            on_floor=False,
            g_dir=1,
            delta=1.0 / 60.0,
            solid_cells=solid,
        )
    assert len(pred.predicted_points) >= 5
    assert pred.is_airborne is True
    assert pred.is_jump_committed is True
    assert pred.predicted_landing.x > 220.0


def test_thompson_sampling_and_wall_ga_evolution() -> None:
    rng = random.Random(42)
    mem: dict[str, dict] = {}
    lmem = AdaptiveAIBrain.ensure_level_memory(mem, 1, rng)

    arm = AdaptiveAIBrain.select_spike_arm(lmem, rng)
    assert arm["name"] in {"Preempt", "Ambush", "LateBait", "ApexCatch"}
    idx = lmem["active_spike_arm"]
    alpha_before = lmem["spike_arms"][idx]["alpha"]
    AdaptiveAIBrain.reward_spike_arm(lmem, 1.0)
    assert lmem["spike_arms"][idx]["alpha"] > alpha_before

    assert lmem["wall_gen"] == 1
    for _ in range(6):
        AdaptiveAIBrain.record_wall_fitness_and_evolve(lmem, 1.1, rng)
    assert lmem["wall_gen"] == 2
    assert len(lmem["wall_pop"]) == 6


def test_platform_fuzzy_modes_and_mcts_stairs() -> None:
    pred = PlayerPredictor()
    pred.reset(Vec2(500.0, 420.0))

    # Player standing directly on top -> CARRY
    carry = AdaptiveAIBrain.evaluate_platform_fuzzy(
        plat_pos=Vec2(500.0, 450.0),
        plat_home=Vec2(500.0, 450.0),
        patrol_range=Vec2(56.0, 0.0),
        predictor=pred,
        player_pos=Vec2(500.0, 420.0),
    )
    assert carry["mode"] == "CARRY"

    # Airborne committed landing right on platform -> DISRUPT-SLIDE
    pred.is_airborne = True
    pred.is_jump_committed = True
    pred.predicted_landing = Vec2(505.0, 450.0)
    disrupt = AdaptiveAIBrain.evaluate_platform_fuzzy(
        plat_pos=Vec2(500.0, 450.0),
        plat_home=Vec2(500.0, 450.0),
        patrol_range=Vec2(56.0, 0.0),
        predictor=pred,
        player_pos=Vec2(410.0, 390.0),
    )
    assert disrupt["mode"] == "DISRUPT-SLIDE"
    assert disrupt["disrupt_strength"] > 0.32

    mcts_res = AdaptiveAIBrain.mcts_select_stair_config(
        stair_pos=Vec2(500.0, 440.0),
        current_config_id=0,
        predictor=pred,
        iterations=16,
        rng=random.Random(7),
    )
    assert 0 <= mcts_res["config_id"] < len(AdaptiveAIBrain.STAIR_CONFIGS)


def test_bot_player_generates_controls() -> None:
    bot = BotPlayer()
    bot.set_path([Vec2(100.0, 580.0), Vec2(400.0, 580.0)])
    player = PlayerExplorer(Vec2(100.0, 600.0))
    player.on_floor = True
    solid = {(c, 15) for c in range(32)}
    cmd = bot.compute_controls(player, 1.0 / 60.0, solid, [], [], [], [Vec2(1140.0, 600.0)])
    assert cmd["move"] == 1.0
