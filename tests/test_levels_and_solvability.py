"""Tests for level JSON loading and LevelSolvabilityChecker across all 5 stages."""

from __future__ import annotations

from trust_issues.ai import LevelSolvabilityChecker
from trust_issues.level_loader import load_level_data
from trust_issues.math_utils import RectF, Vec2


def test_all_five_levels_load_and_are_solvable() -> None:
    expected_tiles = {1: 175, 2: 182, 3: 177, 4: 197, 5: 176}
    for lvl in range(1, 6):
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
