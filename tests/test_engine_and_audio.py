"""Tests for AssetManager, AudioManager, PlayerExplorer, ParticleSystem, and App input handling."""

from __future__ import annotations

import array
import math
from types import SimpleNamespace

import pygame

from trust_issues.app import TrustIssuesApp
from trust_issues.assets import AssetManager
from trust_issues.audio import AudioManager
from trust_issues.config import FIXED_DT
from trust_issues.entities.player import PlayerExplorer
from trust_issues.math_utils import RectF, Vec2
from trust_issues.particles import ParticleSystem
from trust_issues.storage import LocalStorage


class _FakeSound:
    def __init__(self, tag: str = "base") -> None:
        self.tag = tag
        self.volumes: list[float] = []
        self.play_count: int = 0

    def set_volume(self, vol: float) -> None:
        self.volumes.append(vol)

    def play(self) -> None:
        self.play_count += 1


def test_audio_sfx_zero_volume_is_truly_silent() -> None:
    audio = AudioManager(headless=True)
    audio._ready = True
    fake = _FakeSound("jump")
    audio._sfx["jump"] = fake  # type: ignore[assignment]
    audio.set_sfx_volume(0.0)

    audio.play_sfx("jump", 0.05, 0.0)
    assert fake.play_count == 0
    assert fake.volumes == []

    audio.set_sfx_volume(0.0005)
    audio.play_sfx("jump", 0.05, 0.0)
    assert fake.play_count == 0

    audio.set_sfx_volume(0.5)
    audio.play_sfx("jump", 0.05, -100.0)
    assert fake.play_count == 0


def test_audio_pitch_variance_and_pcm_resampler() -> None:
    # Verify pure-stdlib PCM16 resampler alters frame count proportionally to pitch rate.
    frames = 200
    channels = 2
    samples = array.array("h")
    for i in range(frames):
        val = int(12000 * math.sin(2.0 * math.pi * i / 20.0))
        samples.append(val)
        samples.append(val)
    raw = samples.tobytes()

    faster = AudioManager._resample_pcm16(raw, channels, 1.05)
    slower = AudioManager._resample_pcm16(raw, channels, 0.95)
    assert len(faster) < len(raw)
    assert len(slower) > len(raw)

    audio = AudioManager(headless=True)
    audio._ready = True
    base = _FakeSound("base")
    low = _FakeSound("low")
    high = _FakeSound("high")
    audio._sfx["jump"] = base  # type: ignore[assignment]
    audio._sfx_variants["jump"] = [(0.96, low), (1.0, base), (1.04, high)]  # type: ignore[list-item]
    audio.set_sfx_volume(1.0)

    chosen_tags = set()
    for _ in range(40):
        picked = audio._pick_variant("jump", base, 0.06)  # type: ignore[arg-type]
        chosen_tags.add(picked.tag)  # type: ignore[attr-defined]
    assert chosen_tags == {"low", "base", "high"}

    exact = audio._pick_variant("jump", base, 0.0)  # type: ignore[arg-type]
    assert exact is base


def test_tint_surface_no_stale_id_cache_reuse() -> None:
    if not pygame.get_init():
        pygame.init()

    red_surf = pygame.Surface((8, 8), pygame.SRCALPHA)
    red_surf.fill((255, 0, 0, 255))
    tinted_red = AssetManager.tint_surface(red_surf, (200, 200, 200, 255))
    assert tinted_red.get_at((4, 4)).r == 200
    assert tinted_red.get_at((4, 4)).b == 0

    # Replace contents in-place (simulating mutated surface or reused memory address at same id()).
    red_surf.fill((0, 0, 255, 255))
    tinted_blue = AssetManager.tint_surface(red_surf, (200, 200, 200, 255))
    px = tinted_blue.get_at((4, 4))
    assert px.r == 0
    assert px.b == 200


def test_asset_manager_quantized_scaling_cache() -> None:
    if not pygame.get_init():
        pygame.init()
    assets = AssetManager(headless=True)
    s1 = assets.get_sprite_scaled_cached("sprites/explorer.png", 51, 51, flip_x=False, flip_y=False)
    s2 = assets.get_sprite_scaled_cached("sprites/explorer.png", 52, 52, flip_x=False, flip_y=False)
    assert s1 is s2
    assert s1.get_size() == (52, 52)

    w1 = assets.get_walk_frame_scaled(0, 59, 59, flip_x=True, flip_y=False)
    w2 = assets.get_walk_frame_scaled(0, 60, 60, flip_x=True, flip_y=False)
    assert w1 is w2
    assert w1.get_size() == (60, 60)


def test_player_initial_facing_and_respawn() -> None:
    player = PlayerExplorer(Vec2(1100.0, 400.0), initial_facing=-1)
    assert player.initial_facing == -1
    assert player._facing == -1

    # Turn right during movement, then respawn should restore initial_facing (-1).
    floor = (RectF(0.0, 400.0, 1280.0, 40.0), None)
    player.physics_step(FIXED_DT, 1.0, False, False, False, [floor])
    assert player._facing == 1

    player.die("spike")
    player.respawn()
    assert player._facing == -1


def test_player_callbacks_jump_land_dash() -> None:
    player = PlayerExplorer(Vec2(200.0, 400.0))
    jumps: list[tuple[Vec2, int]] = []
    lands: list[tuple[Vec2, int, float]] = []
    dashes: list[tuple[Vec2, int]] = []
    player.on_jump.append(lambda pos, g: jumps.append((pos, g)))
    player.on_land.append(lambda pos, g, spd: lands.append((pos, g, spd)))
    player.on_dash.append(lambda pos, d: dashes.append((pos, d)))

    floor = (RectF(0.0, 400.0, 1280.0, 40.0), None)
    # Settle on floor.
    for _ in range(3):
        player.physics_step(FIXED_DT, 0.0, False, False, False, [floor])
    assert player.on_floor

    # Trigger jump.
    player.physics_step(FIXED_DT, 0.0, True, False, False, [floor])
    assert len(jumps) == 1
    assert jumps[0][1] == 1

    # Wait until landing back on floor.
    for _ in range(90):
        player.physics_step(FIXED_DT, 0.0, False, False, False, [floor])
        if lands:
            break
    assert len(lands) == 1
    assert lands[0][2] > 90.0

    # Trigger dash.
    player.physics_step(FIXED_DT, 1.0, False, False, True, [floor])
    assert len(dashes) == 1
    assert dashes[0][1] == 1


def test_player_wall_crush_detection_horizontal_and_vertical() -> None:
    # Horizontal crush: moving TrapWall pins player against a static wall (<12px gap).
    class _FakeWall:
        def __init__(self, move_offset: Vec2, frame_delta: Vec2, state: str = "MOVING") -> None:
            self.move_offset = move_offset
            self.frame_delta = frame_delta
            self.state = state

    player = PlayerExplorer(Vec2(205.0, 400.0))
    deaths: list[str] = []
    player.on_died.append(deaths.append)

    moving_wall = _FakeWall(Vec2(80.0, 0.0), Vec2(6.0, 0.0))
    trap_rect = (RectF(160.0, 320.0, 40.0, 80.0), moving_wall)
    static_wall = (RectF(210.0, 320.0, 40.0, 80.0), None)  # 10px gap between x=200 and x=210
    floor = (RectF(0.0, 400.0, 600.0, 40.0), None)

    player.physics_step(FIXED_DT, 0.0, False, False, False, [trap_rect, static_wall, floor])
    assert player.is_dead
    assert deaths == ["wall"]

    # Reverse collider order should still detect the crush (15px gap overlapping wall + static).
    player_rev = PlayerExplorer(Vec2(200.0, 400.0))
    deaths_rev: list[str] = []
    player_rev.on_died.append(deaths_rev.append)
    trap_rect_15 = (RectF(155.0, 320.0, 40.0, 80.0), moving_wall)  # 15px gap between x=195 and x=210
    player_rev.physics_step(FIXED_DT, 0.0, False, False, False, [trap_rect_15, static_wall, floor])
    assert player_rev.is_dead
    assert deaths_rev == ["wall"]

    # Vertical crush: moving TrapWall descending onto player standing on floor.
    player_v = PlayerExplorer(Vec2(200.0, 400.0))
    deaths_v: list[str] = []
    player_v.on_died.append(deaths_v.append)
    down_wall = _FakeWall(Vec2(0.0, 80.0), Vec2(0.0, 8.0))
    ceiling_trap = (RectF(180.0, 320.0, 40.0, 42.0), down_wall)  # bottom=362 overlaps player top=354
    player_v.physics_step(FIXED_DT, 0.0, False, False, False, [ceiling_trap, floor])
    assert player_v.is_dead
    assert deaths_v == ["wall"]

    # Safe corridor (40px wide) next to a moving wall must NOT kill the player.
    player_safe = PlayerExplorer(Vec2(215.0, 400.0))
    trap_far = (RectF(150.0, 320.0, 40.0, 80.0), moving_wall)
    static_far = (RectF(230.0, 320.0, 40.0, 80.0), None)
    player_safe.physics_step(FIXED_DT, 0.0, False, False, False, [trap_far, static_far, floor])
    assert not player_safe.is_dead


def test_app_latches_short_jump_and_dash_taps() -> None:
    app = TrustIssuesApp(headless=True, start_level=1)
    assert app.director is not None

    captured: list[tuple[bool, bool, bool]] = []
    orig_step = app.director.step

    def _spy(dt: float, move: float, jp: bool, jr: bool, dp: bool) -> None:
        captured.append((jp, jr, dp))
        orig_step(dt, move, jp, jr, dp)

    app.director.step = _spy  # type: ignore[method-assign]

    # Fast jump tap (both KEYDOWN and KEYUP before the next physics step).
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    app.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_SPACE))
    app.step(FIXED_DT)
    assert captured[-1] == (True, True, False)

    # Next frame must not re-fire the consumed latch.
    app.step(FIXED_DT)
    assert captured[-1] == (False, False, False)

    # Fast dash tap using secondary key (K).
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_k))
    app.handle_event(pygame.event.Event(pygame.KEYUP, key=pygame.K_k))
    app.step(FIXED_DT)
    assert captured[-1] == (False, False, True)

    # Custom binding should be respected.
    app.game_state.key_bindings["dash"] = pygame.K_j
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_j))
    app.step(FIXED_DT)
    assert captured[-1] == (False, False, True)


def test_app_zoom_transition_blocks_input_events() -> None:
    app = TrustIssuesApp(headless=True, start_level=1)
    assert app.director is not None

    app.zoom_transition.active = True
    app.paused = False

    # Pause and jump/dash inputs should all be ignored while zoom_transition is active.
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE))
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LSHIFT))
    assert not app.paused
    assert not app._latched_jump_pressed
    assert not app._latched_dash_pressed

    # Ending zoom_transition should leave no leaked taps.
    app.zoom_transition.active = False
    assert not app._latched_jump_pressed
    assert not app._latched_dash_pressed


def test_app_syncs_stage_intro_and_honors_hitstop() -> None:
    app = TrustIssuesApp(headless=True, start_level=1)
    assert app.hud is not None
    assert app.director is not None

    # Sync stage_intro_active from hud.is_intro_active (works via attribute contract).
    fake_hud = SimpleNamespace(
        is_intro_active=True,
        update=lambda dt, mpos, dismiss: None,
        handle_event=lambda ev, mpos: False,
        cleanup=lambda: None,
        render=lambda s, a: None,
    )
    app.hud = fake_hud  # type: ignore[assignment]
    app.step(FIXED_DT)
    assert app.game_state.stage_intro_active is True

    fake_hud.is_intro_active = False
    app.step(FIXED_DT)
    assert app.game_state.stage_intro_active is False

    # Hitstop skips director.step when not headless and decrements timer.
    app.headless = False
    called = 0

    def _count_step(*_args: object, **_kwargs: object) -> None:
        nonlocal called
        called += 1

    app.director.step = _count_step  # type: ignore[method-assign]
    app.director.hitstop_timer = 0.04  # type: ignore[attr-defined]
    app.step(0.02)
    assert called == 0
    assert abs(float(app.director.hitstop_timer) - 0.02) < 1e-6  # type: ignore[attr-defined]
    app.step(0.03)
    assert called == 0
    assert float(app.director.hitstop_timer) == 0.0  # type: ignore[attr-defined]
    app.step(0.016)
    assert called == 1


def test_particle_system_emit_cap_update_and_render() -> None:
    if not pygame.get_init():
        pygame.init()
    ps = ParticleSystem(max_particles=30, max_ambient=12)
    assert ps.ambient_count == 12
    assert ps.count == 0

    ps.emit_dust(Vec2(100.0, 200.0), gravity_dir=1, count=6)
    ps.emit_dash((120.0, 200.0), direction=-1, count=8)
    ps.emit_sparkle(Vec2(150.0, 180.0), color=(245, 206, 82), count=14)
    ps.emit_death(Vec2(200.0, 220.0), color=(242, 92, 79), count=18)
    assert ps.count == 30  # Capped cleanly at max_particles

    ps.update(0.05, ambient_color=(180, 130, 255), gravity_dir=-1)
    assert 0 < ps.count <= 30

    surf = pygame.Surface((320, 240))
    ps.render(surf)

    # All burst particles should eventually expire cleanly.
    for _ in range(40):
        ps.update(0.05, ambient_color=(180, 130, 255), gravity_dir=-1)
    assert ps.count == 0
    assert ps.ambient_count == 12


def test_app_toggle_fullscreen_and_f11_hotkey() -> None:
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    assert app.is_fullscreen is False
    app.toggle_fullscreen()
    assert app.is_fullscreen is True
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F11, mod=0))
    assert app.is_fullscreen is False
    app.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=pygame.KMOD_ALT))
    assert app.is_fullscreen is True


def test_audio_squared_curve_and_music_ducking() -> None:
    audio = AudioManager(headless=True)
    audio._ready = True
    fake = _FakeSound("gear")
    audio._sfx["gear"] = fake  # type: ignore[assignment]

    audio.set_sfx_volume(0.5)
    audio.play_sfx("gear", 0.0, 0.0)
    assert fake.play_count == 1
    assert abs(fake.volumes[-1] - (0.63 * 0.25)) < 1e-4

    audio.set_music_volume(0.5)
    assert abs(audio._effective_music_volume() - (0.32 * 0.25 * 1.0)) < 1e-4
    audio.set_music_duck(0.45)
    assert abs(audio._effective_music_volume() - (0.32 * 0.25 * 0.45)) < 1e-4
    audio.set_music_duck(0.01)  # clamped to 0.15
    assert abs(audio._effective_music_volume() - (0.32 * 0.25 * 0.15)) < 1e-4


def test_director_trauma_shake_decays_during_hitstop_and_reduce_flash() -> None:
    from trust_issues.entities.traps import TrapFloor

    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    app.load_level(5, use_shatter=False)
    d = app.director
    assert d is not None

    # Trauma^2 shake produces smooth non-zero offset and decays cleanly to (0, 0)
    d.add_shake_trauma(0.8)
    d.tick_realtime_fx(1.0 / 60.0)
    assert d.camera_offset.x != 0.0 or d.camera_offset.y != 0.0
    for _ in range(90):
        d.tick_realtime_fx(1.0 / 60.0)
    assert d._shake_trauma == 0.0
    assert d.camera_offset.x == 0.0 and d.camera_offset.y == 0.0

    # Reduce Flash caps gravity flash alpha and halves gravity shake trauma
    app.game_state.set_reduce_flash_enabled(True)
    d._trigger_gravity_flip("Spike")
    assert d._grav_flash_alpha <= 0.12

    # Hitstop still ticks trauma shake in real time when headless=False path is simulated
    app.headless = False
    d.hitstop_timer = 0.05
    d._shake_trauma = 0.6
    before_trauma = d._shake_trauma
    app.step(1.0 / 60.0)
    assert d._shake_trauma < before_trauma
    app.headless = True

    # Non-color telegraph cue changes TrapFloor rendered pixels
    surf_solid = pygame.Surface((80, 80), pygame.SRCALPHA)
    surf_tele = pygame.Surface((80, 80), pygame.SRCALPHA)
    fl = TrapFloor()
    fl.position = Vec2(40.0, 40.0)
    fl.width_tiles = 1
    fl.depth_tiles = 1
    fl.render(surf_solid, app.assets)
    fl.state = "TELEGRAPH"
    fl.render(surf_tele, app.assets)
    assert pygame.image.tobytes(surf_solid, "RGBA") != pygame.image.tobytes(surf_tele, "RGBA")

