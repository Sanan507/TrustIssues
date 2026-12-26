"""Integration tests for PlayerExplorer physics and TrapDirector across all 6 levels."""

from __future__ import annotations

import random

import pygame

from trust_issues.assets import AssetManager
from trust_issues.audio import AudioManager
from trust_issues.director import TrapDirector
from trust_issues.entities import AgentSpeechBubble, PlayerExplorer, TrapStairs
from trust_issues.game_state import GameState
from trust_issues.math_utils import RectF, Vec2
from trust_issues.stage_themes import (
    STAGE_THEMES,
    apply_stage_theme_to_bg,
    get_stage_theme,
    render_antigravity_cues,
)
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


def test_trap_director_headless_bot_sim_all_six_levels() -> None:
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

        # A verified path alone does not prove the bot can execute it.
        for _ in range(1200 - 120):
            if director.last_cleared_portal_pos is not None:
                break
            director.step(1.0 / 60.0)
        assert director.last_cleared_portal_pos is not None, (
            lvl, director.player.position, director.bot_player.status_text, gs.deaths
        )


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


def test_stage_six_left_facing_spawn() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    for lvl in range(1, 6):
        gs = GameState(storage=LocalStorage(persist=False), audio=audio)
        d = TrapDirector(lvl, gs, audio, assets, rng=random.Random(lvl))
        assert d.player.initial_facing == 1
        assert d.player._facing == 1

    gs6 = GameState(storage=LocalStorage(persist=False), audio=audio)
    d6 = TrapDirector(6, gs6, audio, assets, rng=random.Random(6))
    assert d6.player.spawn_position.x > 960.0
    assert d6.player.initial_facing == -1
    assert d6.player._facing == -1


def test_stage_themes_unique_across_all_six_stages() -> None:
    assert set(STAGE_THEMES.keys()) == {1, 2, 3, 4, 5, 6}
    names = [get_stage_theme(lvl).name for lvl in range(1, 7)]
    bg_tints = [get_stage_theme(lvl).bg_tint for lvl in range(1, 7)]
    tile_accents = [get_stage_theme(lvl).tile_accent_rgb for lvl in range(1, 7)]
    particle_colors = [get_stage_theme(lvl).ambient_particle_color for lvl in range(1, 7)]

    assert len(set(names)) == 6
    assert len(set(bg_tints)) == 6
    assert len(set(tile_accents)) == 6
    assert len(set(particle_colors)) == 6

    base = pygame.Surface((160, 90), pygame.SRCALPHA)
    base.fill((180, 180, 180, 255))
    graded_1 = apply_stage_theme_to_bg(base, get_stage_theme(1))
    graded_5 = apply_stage_theme_to_bg(base, get_stage_theme(5))
    assert graded_1.get_at((80, 45)) != graded_5.get_at((80, 45))
    render_antigravity_cues(graded_5, 160, 90, 0.5)


def test_speech_bubble_dark_contrast_and_deoverlap() -> None:
    bubble = AgentSpeechBubble()
    assert bubble._bg_color == (22, 27, 40)
    assert bubble._text_color == (245, 246, 250)
    # High luminance contrast between dark slate background and crisp light text
    br, bg_, bb = bubble._bg_color
    tr, tg, tb = bubble._text_color
    bg_luma = 0.2126 * br + 0.7152 * bg_ + 0.0722 * bb
    txt_luma = 0.2126 * tr + 0.7152 * tg + 0.0722 * tb
    assert txt_luma - bg_luma > 190.0

    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False), audio=audio)
    d = TrapDirector(1, gs, audio, assets, rng=random.Random(7))

    for ag in d.agents:
        ag.set_anchor_immediate(Vec2(480.0, 280.0))
        ag.show_callout("Overlap test!", duration=2.0, force=True)
        ag.speech_bubble.update(0.25, ag.position)

    d._deoverlap_agent_bubbles()
    rects = [ag.speech_bubble.get_screen_rect() for ag in d.agents if ag.speech_bubble.visible]
    assert len(rects) == 3
    for i in range(len(rects)):
        for j in range(i + 1, len(rects)):
            assert not rects[i].intersects(rects[j]), f"Bubbles {i} and {j} still overlap"


def test_enriched_debug_telemetry_payload() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False), audio=audio)
    d = TrapDirector(1, gs, audio, assets, rng=random.Random(11))
    d.step(1.0 / 60.0, move_input=1.0)

    tel = d.get_debug_telemetry()
    for key in (
        "strategy",
        "path_verified",
        "wall_gen",
        "wall_fit",
        "spike_arm",
        "spike_sample",
        "platform_mode",
        "stair_config",
        "stair_score",
        "approved",
        "vetoed",
        "verify_ms",
        "bot_status",
        "spike_arms",
        "wall_fitness_history",
        "wall_genome",
        "fuzzy",
        "stair_visits",
        "kalman",
    ):
        assert key in tel, f"Missing telemetry key: {key}"

    assert len(tel["spike_arms"]) == 4
    assert sum(1 for a in tel["spike_arms"] if a["active"]) == 1
    for arm in tel["spike_arms"]:
        assert set(arm.keys()) == {"name", "alpha", "beta", "pulls", "hits", "active"}

    assert isinstance(tel["wall_fitness_history"], list) and len(tel["wall_fitness_history"]) >= 1
    assert set(tel["wall_genome"].keys()) == {"range_mult", "telegraph_scale", "combo_weight", "lead_time"}
    assert set(tel["fuzzy"].keys()) == {"mode", "mu_land", "mu_air", "mu_near", "disrupt"}
    assert isinstance(tel["stair_visits"], list) and len(tel["stair_visits"]) == 5
    assert set(tel["kalman"].keys()) == {"vx", "vy", "has_landing", "ttl", "gain_pos", "innovation_px"}


def test_ai_memory_saved_on_death_and_clear_and_astar_budget() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False), audio=audio)
    save_calls = 0

    def _spy_save() -> None:
        nonlocal save_calls
        save_calls += 1

    gs.save_ai_memory = _spy_save  # type: ignore[method-assign]
    d = TrapDirector(1, gs, audio, assets, rng=random.Random(3))

    d._on_player_died("spike")
    assert save_calls == 1
    d._on_portal_cleared(d.exit_portals[0])
    assert save_calls == 2

    # Mid-frame A* budget allows at most 1 uncached check per frame, then serves cache
    d._astar_checks_this_frame = 0
    d._astar_cache.clear()
    first = d._cached_find_solvable_path(
        d._active_plan_holes,
        d._active_plan_walls,
        d._active_plan_spikes,
        d.player.spawn_position,
        [],
    )
    assert first is not None
    assert d._astar_checks_this_frame == 1
    # Cache hit does not spend extra budget
    cached = d._cached_find_solvable_path(
        d._active_plan_holes,
        d._active_plan_walls,
        d._active_plan_spikes,
        d.player.spawn_position,
        [],
    )
    assert cached is first
    assert d._astar_checks_this_frame == 1
    # Distinct uncached query is throttled within the same frame
    second = d._cached_find_solvable_path(
        d._active_plan_holes,
        d._active_plan_walls,
        d._active_plan_spikes,
        Vec2(d.player.spawn_position.x + 80.0, d.player.spawn_position.y),
        [],
    )
    assert second is None


def test_trap_stairs_render_all_states() -> None:
    assets = AssetManager(headless=True)
    surf = pygame.Surface((320, 240), pygame.SRCALPHA)
    st = TrapStairs()
    st.visible = True
    st.configure_and_reset(Vec2(160.0, 120.0))
    for state in ("READY", "TELEGRAPH", "SHIFTED", "REWINDING"):
        st.state = state
        st._step_active[1] = False  # verify inactive ghost dashed slot path too
        st.render(surf, assets)
        st._step_active[1] = True


def test_dynamic_trap_variety_across_all_six_levels() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)

    for lvl in range(1, 7):
        gs = GameState(storage=LocalStorage(persist=False), audio=audio)
        d = TrapDirector(lvl, gs, audio, assets, rng=random.Random(200 + lvl))

        hole_cols: list[tuple[int, ...]] = []
        wall_cols: list[tuple[int, ...]] = []
        spike_layouts: list[tuple[tuple[int, int], ...]] = []
        btn_spike_layouts: list[tuple[tuple[int, int], ...]] = []

        for attempt in range(6):
            if attempt > 0:
                d.plan_collective_ambush(True)
            assert d._path_verified is True, f"Stage {lvl} attempt {attempt} failed solvability"
            for s in d._active_plan_spikes:
                for w in d._active_plan_walls:
                    assert not s["rect"].intersects(TrapDirector._wall_swept_rect(w))
                for h in d._active_plan_holes:
                    assert not s["rect"].intersects(TrapDirector._hole_band_rect(h, 12.0))

            hole_cols.append(
                tuple(sorted(int(f.position.x // 40) for f in d.floors if f.visible and f.role != "button"))
            )
            wall_cols.append(
                tuple(
                    sorted(
                        int(w.home_position.x // 40)
                        for w in d.walls
                        if w.visible and w.role != "button"
                    )
                )
            )
            spike_layouts.append(
                tuple(
                    sorted(
                        (int(s.position.x // 40), int(s.position.y // 40))
                        for s in d.spikes
                        if s.visible and s.role != "button" and not s.always_extended
                    )
                )
            )
            if lvl == 2:
                btns = [s for s in d._button_spikes if not s.always_extended]
                assert all(s.role == "button" and s.group_id == "npc_wave" for s in btns)
                btn_spike_layouts.append(
                    tuple(sorted((int(s.position.x // 40), int(s.position.y // 40)) for s in btns))
                )

        assert len(set(hole_cols)) >= 3, f"Stage {lvl} holes too repetitive: {hole_cols}"
        assert len(set(wall_cols)) >= 3, f"Stage {lvl} walls too repetitive: {wall_cols}"
        assert len(set(spike_layouts)) >= 4, f"Stage {lvl} spikes too repetitive: {spike_layouts}"
        if len(set(hole_cols)) == 2:
            assert not all(hole_cols[i] == hole_cols[i + 2] for i in range(len(hole_cols) - 2))
        if lvl == 2:
            assert len(set(btn_spike_layouts)) >= 3, f"L2 button spikes too static: {btn_spike_layouts}"


def test_speech_bubble_avoids_sibling_agent_sprite() -> None:
    assets = AssetManager(headless=True)
    audio = AudioManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False), audio=audio)
    d = TrapDirector(1, gs, audio, assets, rng=random.Random(19))
    assert len(d.agents) >= 2

    speaker, sibling = d.agents[0], d.agents[1]
    speaker.set_anchor_immediate(Vec2(400.0, 320.0))
    sibling.set_anchor_immediate(Vec2(400.0, 270.0))
    for ag in d.agents[2:]:
        ag.speech_bubble.hide_immediate()
    speaker.show_callout("Watch out!", duration=2.0, force=True)
    speaker.speech_bubble.update(0.25, speaker.position)

    sib_sprite_rect = RectF(sibling.position.x - 26.0, sibling.position.y - 24.0, 52.0, 48.0)
    assert speaker.speech_bubble.get_screen_rect().intersects(sib_sprite_rect)
    d._deoverlap_agent_bubbles()
    assert not speaker.speech_bubble.get_screen_rect().intersects(sib_sprite_rect)






