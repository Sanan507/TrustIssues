"""Tests for level JSON loading and LevelSolvabilityChecker across all 5 stages."""

from __future__ import annotations

import random

from trust_issues.ai import AdaptiveAIBrain, LevelSolvabilityChecker
from trust_issues.assets import AssetManager
from trust_issues.audio import AudioManager
from trust_issues.director import TrapDirector
from trust_issues.game_state import GameState
from trust_issues.level_loader import load_level_data
from trust_issues.math_utils import RectF, Vec2
from trust_issues.storage import LocalStorage


def test_all_five_levels_load_and_are_solvable() -> None:
    expected_tiles = {1: 175, 2: 182, 3: 177, 4: 197, 5: 176, 6: 197}
    for lvl in range(1, 7):
        data = load_level_data(lvl)
        assert data["level_number"] == lvl
        assert len(data["solid_cells"]) == expected_tiles[lvl]
        assert len(data["gears"]) == 3
        assert len(data["agents"]) == 3

        solid = {(int(c), int(r)) for c, r in data["solid_cells"]}
        spawn = Vec2(float(data["player_spawn"][0]), float(data["player_spawn"][1]))
        goals = [Vec2(float(p["pos"][0]), float(p["pos"][1])) for p in data["portals"]]
        res = LevelSolvabilityChecker.find_solvable_path(
            base_solid_cells=solid,
            holes=[],
            walls=[],
            spikes=[],
            spawn_pos=spawn,
            goal_positions=goals,
            check_inverted_ceiling=bool(data.get("gravity_on_laugh", False)),
        )
        assert res["solvable"] is True, f"Stage {lvl} failed base solvability check"
        assert len(res["path_points"]) >= 2


def test_solvability_checker_rejects_full_height_wall_barricade() -> None:
    data = load_level_data(1)
    solid = {(int(c), int(r)) for c, r in data["solid_cells"]}
    spawn = Vec2(float(data["player_spawn"][0]), float(data["player_spawn"][1]))
    goals = [Vec2(float(p["pos"][0]), float(p["pos"][1])) for p in data["portals"]]

    impassable_wall = {
        "rect_idle": RectF(600.0, 40.0, 40.0, 600.0),
        "rect_shifted": RectF(600.0, 40.0, 40.0, 600.0),
    }
    solvable = LevelSolvabilityChecker.is_level_solvable(
        base_solid_cells=solid,
        holes=[],
        walls=[impassable_wall],
        spikes=[],
        spawn_pos=spawn,
        goal_positions=goals,
    )
    assert solvable is False


def test_platforms_and_stairs_are_reachable_clear_and_useful() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    for lvl in range(1, 7):
        for seed in (1, 42, 100):
            gs = GameState(storage=LocalStorage(persist=False), audio=audio)
            director = TrapDirector(lvl, gs, audio, assets, rng=random.Random(seed))

            vis_plats = [p for p in director.platforms if p.visible]
            vis_stairs = [s for s in director.stairs if s.visible]
            assert len(vis_plats) >= 1, f"L{lvl} seed={seed} missing visible platform"
            assert len(vis_plats) + len(vis_stairs) >= 1

            # Verify every placed platform stays clear and within safe fuzzy bounds
            for p in vis_plats:
                swept = RectF(
                    p.safe_min.x - 40.0,
                    p.safe_min.y - 11.0,
                    (p.safe_max.x - p.safe_min.x) + 80.0,
                    (p.safe_max.y - p.safe_min.y) + 22.0,
                )
                assert director._is_rect_clear_for_dynamic(swept, 56.0, [])
                p.apply_fuzzy_decision(
                    {"mode": "DISRUPT-SLIDE", "target_offset": Vec2(999.0, 999.0)},
                    0.5,
                )
                assert p.safe_min.x <= p.position.x <= p.safe_max.x
                assert p.safe_min.y <= p.position.y <= p.safe_max.y
                p.position = p.home_position

            # Verify every stair config stays clear of solids, gears, and walls
            for st in vis_stairs:
                for cfg in AdaptiveAIBrain.STAIR_CONFIGS:
                    for sr in st.get_step_rects_for_config(cfg):
                        assert director._is_rect_clear_for_dynamic(sr, 50.0, [])

            # Verify all base upper ledges, platforms, stairs, and gears are reachable
            surfaces = director._get_base_surfaces()
            for p in vis_plats:
                surfaces.append(
                    {
                        "lx": p.home_position.x - 40.0,
                        "rx": p.home_position.x + 40.0,
                        "y": p.home_position.y - 11.0,
                        "is_base": False,
                    }
                )
            for st in vis_stairs:
                surfaces.extend(director._get_stair_surfaces_at(st.position))

            reach = director._compute_reachable_surfaces(surfaces, director.player.spawn_position)
            assert all(reach), f"L{lvl} seed={seed} has unreachable surfaces: {reach}"
            gears_ok = director._compute_gear_reachability(surfaces, reach)
            assert all(gears_ok), f"L{lvl} seed={seed} has unreachable gears: {gears_ok}"

