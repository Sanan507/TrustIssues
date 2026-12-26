"""Unit tests for AI predictor, brain, bot player, and game state AI persistence."""

from __future__ import annotations

import math
import random
from pathlib import Path

from trust_issues.ai import AdaptiveAIBrain, BotPlayer, LevelSolvabilityChecker, PlayerPredictor
from trust_issues.ai.adaptive_ai_brain import WALL_FITNESS_HISTORY_CAP, sanitize_ai_memory
from trust_issues.entities import PlayerExplorer
from trust_issues.game_state import AI_MEMORY_KEY, GameState
from trust_issues.math_utils import RectF, Vec2
from trust_issues.storage import LocalStorage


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
    assert 0.0 < pred.kalman_gain_pos < 1.0
    assert 0.0 < pred.kalman_gain_vel < 1.0
    assert pred.innovation_px > 0.0
    assert math.isfinite(pred.innovation_px)

    # Shorter arc lands inside the 0.67s horizon and snaps exactly to floor top (15 * 40 = 600)
    pred.reset(Vec2(200.0, 500.0))
    pred.update_and_predict(
        meas_pos=Vec2(204.0, 500.0),
        meas_vel=Vec2(200.0, -180.0),
        on_floor=False,
        g_dir=1,
        delta=1.0 / 60.0,
        solid_cells=solid,
    )
    assert pred.has_landing is True
    assert pred.predicted_landing.y == 600.0
    assert pred.predicted_landing.x > 204.0


def test_player_predictor_flat_ground_preserves_vx() -> None:
    pred = PlayerPredictor()
    solid = {(c, 15) for c in range(32)}
    pred.reset(Vec2(120.0, 600.0))
    pred.update_and_predict(
        meas_pos=Vec2(124.0, 600.0),
        meas_vel=Vec2(240.0, 0.0),
        on_floor=True,
        g_dir=1,
        delta=1.0 / 60.0,
        solid_cells=solid,
    )
    assert pred.predicted_points[-1].x > pred.est_pos.x + 80.0
    assert pred.predicted_points[-1].y == 600.0


def test_player_predictor_inverted_gravity_ceiling() -> None:
    pred = PlayerPredictor()
    solid = {(c, 0) for c in range(32)}
    # Flat ceiling walking: bottom-center feet y = 40.0 (ceiling bottom) + 46.0 (height) = 86.0
    pred.reset(Vec2(160.0, 86.0))
    pred.update_and_predict(
        meas_pos=Vec2(164.0, 86.0),
        meas_vel=Vec2(220.0, 0.0),
        on_floor=True,
        g_dir=-1,
        delta=1.0 / 60.0,
        solid_cells=solid,
    )
    assert pred.predicted_points[-1].x > pred.est_pos.x + 70.0
    assert pred.predicted_points[-1].y == 86.0

    # Airborne rising toward ceiling -> snaps accurately to (0 + 1) * 40 + 46 = 86.0
    pred.reset(Vec2(160.0, 200.0))
    pred.update_and_predict(
        meas_pos=Vec2(162.0, 200.0),
        meas_vel=Vec2(180.0, -320.0),
        on_floor=False,
        g_dir=-1,
        delta=1.0 / 60.0,
        solid_cells=solid,
    )
    assert pred.has_landing is True
    assert pred.predicted_landing.y == 86.0
    assert pred.predicted_landing.x > 162.0


def test_thompson_sampling_and_wall_ga_evolution() -> None:
    rng = random.Random(42)
    mem: dict[str, dict] = {}
    lmem = AdaptiveAIBrain.ensure_level_memory(mem, 1, rng)
    assert lmem["wall_fitness_history"] == [0.5]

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
    assert len(lmem["wall_fitness_history"]) == 7

    for _ in range(20):
        AdaptiveAIBrain.record_wall_fitness_and_evolve(lmem, 1.4, rng)
    assert len(lmem["wall_fitness_history"]) == WALL_FITNESS_HISTORY_CAP


def test_platform_fuzzy_modes_and_mcts_stairs() -> None:
    pred = PlayerPredictor()
    pred.reset(Vec2(500.0, 420.0))
    fuzzy_keys = {"mu_land_close", "mu_airborne", "mu_player_near", "disrupt_rule", "bait_rule"}

    # Player standing directly on top -> CARRY
    carry = AdaptiveAIBrain.evaluate_platform_fuzzy(
        plat_pos=Vec2(500.0, 450.0),
        plat_home=Vec2(500.0, 450.0),
        patrol_range=Vec2(56.0, 0.0),
        predictor=pred,
        player_pos=Vec2(500.0, 420.0),
    )
    assert carry["mode"] == "CARRY"
    assert fuzzy_keys <= set(carry.keys())
    for k in fuzzy_keys:
        assert 0.0 <= carry[k] <= 1.0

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
    assert fuzzy_keys <= set(disrupt.keys())
    assert disrupt["disrupt_rule"] == disrupt["disrupt_strength"]

    # Grounded player close by -> LURE-DRIFT
    pred.is_airborne = False
    pred.is_jump_committed = False
    lure = AdaptiveAIBrain.evaluate_platform_fuzzy(
        plat_pos=Vec2(500.0, 450.0),
        plat_home=Vec2(500.0, 450.0),
        patrol_range=Vec2(56.0, 0.0),
        predictor=pred,
        player_pos=Vec2(430.0, 450.0),
    )
    assert lure["mode"] == "LURE-DRIFT"
    assert fuzzy_keys <= set(lure.keys())
    assert lure["bait_rule"] > 0.28

    iterations = 16
    mcts_res = AdaptiveAIBrain.mcts_select_stair_config(
        stair_pos=Vec2(500.0, 440.0),
        current_config_id=0,
        predictor=pred,
        iterations=iterations,
        rng=random.Random(7),
    )
    assert 0 <= mcts_res["config_id"] < len(AdaptiveAIBrain.STAIR_CONFIGS)
    assert len(mcts_res["action_visits"]) == len(AdaptiveAIBrain.STAIR_CONFIGS)
    assert len(mcts_res["action_means"]) == len(AdaptiveAIBrain.STAIR_CONFIGS)
    assert sum(mcts_res["action_visits"]) == iterations


def test_bot_player_generates_controls() -> None:
    bot = BotPlayer()
    bot.set_path([Vec2(100.0, 600.0), Vec2(400.0, 600.0)])
    player = PlayerExplorer(Vec2(100.0, 600.0))
    player.on_floor = True
    solid = {(c, 15) for c in range(32)}
    cmd = bot.compute_controls(player, 1.0 / 60.0, solid, [], [], [], [Vec2(1140.0, 600.0)])
    assert cmd["move"] == 1.0
    assert cmd["jump_pressed"] is False

    # Wall directly in front (row 14) -> jump
    solid_wall = set(solid) | {(3, 14)}
    bot.reset()
    cmd_wall = bot.compute_controls(player, 1.0 / 60.0, solid_wall, [], [], [], [Vec2(1140.0, 600.0)])
    assert cmd_wall["jump_pressed"] is True
    assert bot.status_text == "Vaulting Wall"


def test_bot_player_inverted_gravity_probes() -> None:
    bot = BotPlayer()
    bot.set_path([Vec2(100.0, 86.0), Vec2(500.0, 86.0)])
    player = PlayerExplorer(Vec2(100.0, 86.0))
    player.on_floor = True
    player.gravity_dir = -1
    ceiling = {(c, 0) for c in range(32)}

    cmd_flat = bot.compute_controls(player, 1.0 / 60.0, ceiling, [], [], [], [Vec2(1140.0, 86.0)])
    assert cmd_flat["move"] == 1.0
    assert cmd_flat["jump_pressed"] is False

    # Ceiling gap ahead (remove col 3, row 0) -> Clearing Pit jump
    ceiling_gap = set(ceiling) - {(3, 0)}
    bot.reset()
    cmd_gap = bot.compute_controls(player, 1.0 / 60.0, ceiling_gap, [], [], [], [Vec2(1140.0, 86.0)])
    assert cmd_gap["jump_pressed"] is True
    assert bot.status_text == "Clearing Pit"

    # Wall hanging from ceiling (col 3, row 1) -> Vaulting Wall jump
    ceiling_wall = set(ceiling) | {(3, 1)}
    bot.reset()
    cmd_wall = bot.compute_controls(player, 1.0 / 60.0, ceiling_wall, [], [], [], [Vec2(1140.0, 86.0)])
    assert cmd_wall["jump_pressed"] is True
    assert bot.status_text == "Vaulting Wall"


def test_ai_memory_sanitization_and_persistence(tmp_path: Path) -> None:
    corrupt = {
        "bad_key": {"wall_gen": 2},
        "0": {"wall_gen": 2},
        "1": {
            "spike_arms": [{"alpha": float("nan"), "beta": 999.0, "pulls": True, "hits": -5}] * 4,
            "active_spike_arm": 99,
            "last_spike_sample": float("inf"),
            "wall_gen": 0,
            "wall_pop": [
                {
                    "range_mult": 10.0,
                    "telegraph_scale": 0.1,
                    "combo_weight": 5.0,
                    "lead_time": -1.0,
                    "fitness": 99.0,
                }
                for _ in range(3)
            ],
            "active_wall_idx": 99,
            "wall_best_fitness": 12.0,
            "wall_fitness_history": [float(i) * 0.2 for i in range(1, 30)],
            "total_attempts": -3,
        },
        "2": "not_a_dict",
    }
    clean = sanitize_ai_memory(corrupt)
    assert list(clean.keys()) == ["1"]
    l1 = clean["1"]
    assert l1["spike_arms"][0] == {"alpha": 1.2, "beta": 30.0, "pulls": 0, "hits": 0}
    assert l1["active_spike_arm"] == 3
    assert l1["last_spike_sample"] == 0.5
    assert l1["wall_gen"] == 1
    assert len(l1["wall_pop"]) == 3
    assert l1["wall_pop"][0]["range_mult"] == 1.28
    assert l1["wall_pop"][0]["fitness"] == 5.0
    assert l1["active_wall_idx"] == 2
    assert l1["wall_best_fitness"] == 5.0
    assert len(l1["wall_fitness_history"]) == WALL_FITNESS_HISTORY_CAP
    assert l1["total_attempts"] == 0
    assert sanitize_ai_memory("not_a_dict") == {}

    save_file = tmp_path / "save.json"
    gs = GameState(storage=LocalStorage(file_path=save_file, persist=True))
    lmem = AdaptiveAIBrain.ensure_level_memory(gs.ai_memory, 1, random.Random(11))
    AdaptiveAIBrain.reward_spike_arm(lmem, 2.5)
    AdaptiveAIBrain.record_wall_fitness_and_evolve(lmem, 1.3, random.Random(11))
    gs.save_ai_memory()

    # Reload into fresh GameState from disk
    gs2 = GameState(storage=LocalStorage(file_path=save_file, persist=True))
    assert "1" in gs2.ai_memory
    assert gs2.ai_memory["1"]["spike_arms"][1]["alpha"] == lmem["spike_arms"][1]["alpha"]
    assert gs2.ai_memory["1"]["wall_fitness_history"] == lmem["wall_fitness_history"]

    # Reset AI memory clears both dict and persisted storage key
    gs2.reset_ai_memory()
    assert gs2.ai_memory == {}
    assert gs2.storage.get_value(AI_MEMORY_KEY, None) is None

    # reset_all_progress also clears AI memory
    AdaptiveAIBrain.ensure_level_memory(gs2.ai_memory, 2, random.Random(3))
    gs2.save_ai_memory()
    assert "2" in gs2.ai_memory
    gs2.reset_all_progress()
    assert gs2.ai_memory == {}
    assert gs2.storage.get_value(AI_MEMORY_KEY, None) is None


def test_game_state_timer_pauses_during_stage_intro(tmp_path: Path) -> None:
    gs = GameState(storage=LocalStorage(file_path=tmp_path / "timer.json", persist=False))
    gs.is_running_timer = True
    gs.stage_intro_active = True
    gs.tick_timer(2.5, paused=False)
    assert gs.elapsed_time == 0.0
    assert gs.level_elapsed_time == 0.0
    assert gs._auto_save_accum == 0.0

    gs.stage_intro_active = False
    gs.tick_timer(1.5, paused=False)
    assert gs.elapsed_time == 1.5
    assert gs.level_elapsed_time == 1.5
    assert gs._auto_save_accum == 1.5


def test_bot_player_overhang_escape_and_vertical_bounce_stuck() -> None:
    bot = BotPlayer()
    # Solid floor at row 15, overhang directly above player at col 5 row 12 (open left at col 4)
    solid = {(c, 15) for c in range(32)} | {(5, 12), (6, 12), (7, 12)}
    player = PlayerExplorer(Vec2(220.0, 600.0))  # col 5, standing on floor
    player.on_floor = True
    # Target is directly above the overhang
    bot.set_path([Vec2(220.0, 578.0), Vec2(220.0, 420.0), Vec2(180.0, 420.0)])
    cmd = bot.compute_controls(player, 1.0 / 60.0, solid, [], [], [], [Vec2(1140.0, 600.0)])
    assert cmd["move"] == -1.0
    assert cmd["jump_pressed"] is False
    assert bot.status_text == "Clearing Ledge"

    # Vertical bouncing in place without net horizontal/waypoint progress must trigger needs_repath
    bot2 = BotPlayer()
    bot2.set_path([Vec2(220.0, 578.0), Vec2(600.0, 578.0)])
    p2 = PlayerExplorer(Vec2(220.0, 600.0))
    for i in range(75):
        p2.position = Vec2(220.0, 600.0 - (20.0 if (i % 4 < 2) else 0.0))
        p2.on_floor = i % 4 >= 2
        bot2.compute_controls(p2, 1.0 / 60.0, {(c, 15) for c in range(32)}, [], [], [], [Vec2(600.0, 600.0)])
    assert bot2.needs_repath is True


def test_find_path_from_current_upright_and_inverted() -> None:
    solid = {(c, 0) for c in range(32)} | {(c, 15) for c in range(32)}
    res_up = LevelSolvabilityChecker.find_path_from_current(
        solid, [], [], [], Vec2(120.0, 600.0), [Vec2(900.0, 600.0)], gravity_dir=1
    )
    assert res_up["solvable"] is True
    assert len(res_up["path_points"]) >= 2

    res_inv = LevelSolvabilityChecker.find_path_from_current(
        solid, [], [], [], Vec2(120.0, 86.0), [Vec2(900.0, 40.0)], gravity_dir=-1
    )
    assert res_inv["solvable"] is True
    assert len(res_inv["path_points"]) >= 2


def test_recent_plans_sanitize_round_trip() -> None:
    raw = {
        "2": {
            "recent_plans": {
                "holes": [[7, 15], [99, -3], ["bad", 1], [12, 15], [14, 15], [16, 15], [18, 15], [20, 15]],
                "walls": [[9, 16], [True, 2], [11, 14]],
                "spikes": [[6, 15]],
                "plats": "invalid",
                "stairs": [[8, 11], [14, 9]],
            }
        }
    }
    cleaned = sanitize_ai_memory(raw)
    rp = cleaned["2"]["recent_plans"]
    assert set(rp.keys()) == {"holes", "walls", "spikes", "plats", "stairs"}
    # Invalid entries dropped, out-of-range clamped, list capped at 6
    assert len(rp["holes"]) == 6
    assert rp["holes"][0] == [40, 0]
    assert rp["holes"][-1] == [20, 15]
    assert rp["walls"] == [[9, 16], [11, 14]]
    assert rp["spikes"] == [[6, 15]]
    assert rp["plats"] == []
    assert rp["stairs"] == [[8, 11], [14, 9]]


def test_bot_forecasts_without_moving_player_or_emitting_events() -> None:
    player = PlayerExplorer(Vec2(100, 600))
    player.on_floor = True
    player.bot_controlled = True
    events = []
    player.on_jump.append(lambda *_: events.append("jump"))
    player.on_dash.append(lambda *_: events.append("dash"))
    player.on_land.append(lambda *_: events.append("land"))
    bot = BotPlayer()
    solids = [(RectF(0, 600, 1280, 40), None), (RectF(180, 520, 80, 80), None)]
    bot.compute_controls(
        player, 1 / 60, set(), [], [], [], [Vec2(1140, 600)],
        solids=solids, portal=RectF(1120, 536, 40, 62),
    )
    assert bot.planner.steps
    assert player.position == Vec2(100, 600)
    assert player.velocity == Vec2()
    assert player.bot_controlled and player.on_floor
    assert not events and not player.afterimages
    bot.reset()
    assert not bot.planner.steps
