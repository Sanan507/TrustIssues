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
    for lvl in range(1, 7):
        gs = GameState(storage=LocalStorage(persist=False), audio=audio)
        gs.set_bot_player_enabled(True)
        director = TrapDirector(lvl, gs, audio, assets, rng=random.Random(100 + lvl))
        assert len(director.verified_path_points) >= 2

        for _ in range(120):
            director.step(1.0 / 60.0)
        telemetry = director.get_debug_telemetry()
        assert telemetry["path_verified"] is True
        assert telemetry["approved"] >= 1


def test_progressive_level_difficulty_and_loud_death_sfx() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)

    intensities = []
    for lvl in range(1, 7):
        gs = GameState(storage=LocalStorage(persist=False), audio=audio)
        d = TrapDirector(lvl, gs, audio, assets, rng=random.Random(42))
        intensities.append(d._get_level_intensity())

    for i in range(5):
        cur = intensities[i]
        nxt = intensities[i + 1]
        assert float(nxt["range_mult"]) > float(cur["range_mult"])
        assert float(nxt["telegraph_mult"]) < float(cur["telegraph_mult"])
        assert float(nxt["speed_mult"]) > float(cur["speed_mult"])
        assert float(nxt["stair_cooldown"]) < float(cur["stair_cooldown"])
        cur_total = int(cur["holes"]) + int(cur["walls"]) + int(cur["spikes"])
        nxt_total = int(nxt["holes"]) + int(nxt["walls"]) + int(nxt["spikes"])
        assert nxt_total > cur_total

    # Verify death triggers "death" SFX with boosted volume
    played: list[tuple[str, float]] = []

    class _StubAudio:
        def play_sfx(self, name: str, _var: float = 0.05, volume_offset_db: float = 0.0) -> None:
            played.append((name, volume_offset_db))

    player = PlayerExplorer(Vec2(100.0, 600.0), audio=_StubAudio())  # type: ignore[arg-type]
    player.die("spike")
    assert played == [("death", 5.0)]


def test_dynamic_trap_relocation_near_moving_player() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False), audio=audio)
    d = TrapDirector(5, gs, audio, assets, rng=random.Random(42))

    # Move player to right side and give forward velocity so far traps relocate near player
    d.player.position = Vec2(960.0, 600.0)
    d.player.velocity = Vec2(260.0, 0.0)
    d.player.on_floor = True
    d.predictor.reset(d.player.position)
    d.predictor.est_vel = d.player.velocity
    d._relocate_timer = 0.0

    before_spikes = [sp.position for sp in d.spikes if sp.visible]
    before_walls = [wl.home_position for wl in d.walls if wl.visible]
    before_floors = [fl.position for fl in d.floors if fl.visible]

    d.step(1.0 / 60.0, move_input=1.0)

    after_spikes = [sp.position for sp in d.spikes if sp.visible]
    after_walls = [wl.home_position for wl in d.walls if wl.visible]
    after_floors = [fl.position for fl in d.floors if fl.visible]

    # At least one trap should relocate or relocation timer should arm
    changed = (
        (after_spikes != before_spikes)
        or (after_walls != before_walls)
        or (after_floors != before_floors)
    )
    assert changed or d._relocate_timer > 0.0

    # Verify no spike overlaps any wall (idle or shifted) or hole across all 6 levels
    for lvl in range(1, 7):
        gs_chk = GameState(storage=LocalStorage(persist=False), audio=audio)
        d_chk = TrapDirector(lvl, gs_chk, audio, assets, rng=random.Random(10 + lvl))
        for s in d_chk._active_plan_spikes:
            for w in d_chk._active_plan_walls:
                assert not s["rect"].intersects(TrapDirector._wall_swept_rect(w))
            for h in d_chk._active_plan_holes:
                assert not s["rect"].intersects(TrapDirector._hole_band_rect(h, 12.0))


def test_traps_start_small_and_revert_before_freeing_slot() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False), audio=audio)
    d = TrapDirector(5, gs, audio, assets, rng=random.Random(42))

    # Pool has full capacity, but only 1-2 dynamic traps per type start visible
    dyn_spikes = [sp for sp in d._get_all_dyn_spikes() if sp.role != "button"]
    dyn_walls = [wl for wl in d._get_all_dyn_walls() if wl.role != "button"]
    dyn_floors = [fl for fl in d._get_all_dyn_floors() if fl.role != "button"]
    assert sum(1 for sp in dyn_spikes if sp.visible) <= 2
    assert sum(1 for wl in dyn_walls if wl.visible) <= 1
    assert sum(1 for fl in dyn_floors if fl.visible) <= 1
    assert any(not sp.visible for sp in dyn_spikes)

    # Trigger a visible dynamic wall and floor near spawn, then move far away
    vis_wall = next(wl for wl in dyn_walls if wl.visible)
    vis_wall.state = "SHIFTED"
    vis_wall.position = vis_wall.home_position + vis_wall.move_offset

    vis_floor = next(fl for fl in dyn_floors if fl.visible)
    vis_floor.state = "OPEN"

    d.player.position = Vec2(1100.0, 600.0)
    d.player.velocity = Vec2(0.0, 0.0)
    d._reclaim_redundant_traps()

    # First tick far away starts reverting them instead of vanishing mid-state
    assert vis_wall.visible is True
    assert vis_wall.state == "MOVING_HOME"
    assert vis_floor.visible is True
    assert vis_floor.state == "SOLID"

    # Once revert animations complete, slots are freed (hidden)
    for _ in range(30):
        vis_wall.update(1.0 / 60.0)
        vis_floor.update(1.0 / 60.0, None)
    d._reclaim_redundant_traps()
    assert vis_wall.visible is False
    assert vis_floor.visible is False




