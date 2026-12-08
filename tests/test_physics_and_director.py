"""Integration tests for PlayerExplorer physics and TrapDirector across all 5 levels."""

from __future__ import annotations

import random

from trust_issues.assets import AssetManager
from trust_issues.audio import AudioManager
from trust_issues.director import TrapDirector
from trust_issues.entities import PlayerExplorer
from trust_issues.game_state import GameState
from trust_issues.math_utils import RectF, Vec2
from trust_issues.storage import LocalStorage


def test_player_movement_jump_dash_and_gravity_flip() -> None:
    player = PlayerExplorer(Vec2(100.0, 600.0))
    solids = [(RectF(0.0, 600.0, 1280.0, 120.0), None)]

    # Settle onto floor
    for _ in range(10):
        player.physics_step(1.0 / 60.0, 0.0, False, False, False, solids)
    assert player.on_floor is True
    assert abs(player.position.y - 600.0) < 1e-3

    # Jump
    player.physics_step(1.0 / 60.0, 1.0, True, False, False, solids)
    assert player.velocity.y < -400.0
    assert player.position.y < 600.0

    # Dash
    player.physics_step(1.0 / 60.0, 1.0, False, False, True, solids)
    assert abs(player.velocity.x - 680.0) < 1e-3

    # Gravity flip
    player.set_gravity_dir(-1)
    assert player.gravity_dir == -1


def test_trap_director_headless_bot_sim_all_five_levels() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    for lvl in range(1, 6):
        gs = GameState(storage=LocalStorage(persist=False), audio=audio)
        gs.set_bot_player_enabled(True)
        director = TrapDirector(lvl, gs, audio, assets, rng=random.Random(100 + lvl))
        assert len(director.verified_path_points) >= 2

        for _ in range(120):
            director.step(1.0 / 60.0)
        telemetry = director.get_debug_telemetry()
        assert telemetry["path_verified"] is True
        assert telemetry["approved"] >= 1
