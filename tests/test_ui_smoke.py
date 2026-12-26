"""Headless Pygame UI smoke tests for Title, Story, Play+Debug+Pause, HUD, Settings, and Victory."""

from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from trust_issues.app import TrustIssuesApp
from trust_issues.assets import AssetManager
from trust_issues.audio import SFX_FILES
from trust_issues.config import VIEWPORT_H, VIEWPORT_W
from trust_issues.game_state import GameState
from trust_issues.math_utils import Vec2
from trust_issues.storage import LocalStorage
from trust_issues.ui import AIDebugOverlay, GameHUD, PortalZoomTransition
from trust_issues.ui.screens import SettingsModal


def test_pause_bot_toggle_syncs_intro_timer_and_first_debug_frame() -> None:
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    app.load_level(1, use_shatter=False)
    gs = app.game_state
    assert app.hud.is_intro_active
    app._open_pause()
    app.pause_overlay._toggle_bot()
    assert app.director.player.bot_controlled
    assert not app.hud.is_intro_active and not gs.stage_intro_active
    gs.set_ai_debug_enabled(True)
    app.render_to_canvas()
    assert app.debug_overlay.bot_btn.text.startswith("Bot: ON")
    app._resume_play()
    before = gs.level_elapsed_time
    app.step(1 / 60)
    assert gs.level_elapsed_time > before
    app.load_level(2, use_shatter=False)
    assert not app.hud.is_intro_active
    app._toggle_bot()
    app.render_to_canvas()
    assert not app.director.player.bot_controlled
    assert app.debug_overlay.bot_btn.text.startswith("Bot: OFF")


def test_ui_screens_render_cleanly_headless() -> None:
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    app.render_to_canvas()
    assert app.mode == "title"

    # Open Story screen
    app._start_new_run(play_story=True)
    app.step(1.0 / 60.0)
    app.render_to_canvas()
    assert app.mode == "story"

    # Load Stage 1 with AI Debug Overlay and Pause Overlay
    app.load_level(1, use_shatter=False)
    app.game_state.set_ai_debug_enabled(True)
    app.game_state.set_bot_player_enabled(True)
    for _ in range(15):
        app.step(1.0 / 60.0)
    app.render_to_canvas()

    app._open_pause()
    app.step(1.0 / 60.0)
    app.render_to_canvas()
    assert app.paused is True

    # Load Stage 5 (inverted gravity) and Victory screen
    app.load_level(5, use_shatter=False)
    app.step(1.0 / 60.0)
    app.render_to_canvas()

    app.mode = "victory"
    app.render_to_canvas()


def test_portal_zoom_transition_and_audio_keys() -> None:
    assert "death" in SFX_FILES
    assert "swoosh" in SFX_FILES
    assert "victory" in SFX_FILES

    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    old_s = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    new_s = pygame.Surface((VIEWPORT_W, VIEWPORT_H))

    zoom = PortalZoomTransition()
    swapped = False
    done = False

    def _swap() -> pygame.Surface:
        nonlocal swapped
        swapped = True
        return new_s

    def _done() -> None:
        nonlocal done
        done = True

    zoom.start_zoom_in(old_s, Vec2(1140.0, 600.0), on_swap=_swap, on_done=_done)
    assert zoom.active is True
    for _ in range(55):
        zoom.update(1.0 / 60.0)
        zoom.render(canvas)
    assert swapped is True
    assert done is True
    assert zoom.active is False

    done = False
    zoom.start_zoom_out(new_s, Vec2(100.0, 600.0), on_done=_done)
    assert zoom.active is True
    for _ in range(35):
        zoom.update(1.0 / 60.0)
        zoom.render(canvas)
    assert done is True
    assert zoom.active is False


def test_ai_debug_overlay_full_and_fallback_telemetry() -> None:
    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    gs.set_ai_debug_enabled(True)
    gs.set_bot_player_enabled(True)

    toggled = False
    replanned = False

    def _toggle() -> None:
        nonlocal toggled
        toggled = True

    def _replan() -> None:
        nonlocal replanned
        replanned = True

    overlay = AIDebugOverlay(gs, on_bot_toggle=_toggle, on_replan=_replan)

    full_director = SimpleNamespace(
        get_debug_telemetry=lambda: {
            "strategy": "PinchSync",
            "path_verified": True,
            "wall_gen": 7,
            "wall_fit": 0.84,
            "spike_arm": "Preempt",
            "spike_sample": 0.72,
            "platform_mode": "INTERCEPT",
            "stair_config": "High-Shift",
            "stair_score": 0.68,
            "approved": 42,
            "vetoed": 6,
            "verify_ms": 1.4,
            "bot_status": "Clearing gap",
            "spike_arms": [
                {"name": "Preempt", "alpha": 5.2, "beta": 2.2, "pulls": 6, "hits": 4, "active": True},
                {"name": "Ambush", "alpha": 2.2, "beta": 3.2, "pulls": 4, "hits": 1, "active": False},
                {"name": "LateBait", "alpha": 1.2, "beta": 2.2, "pulls": 1, "hits": 0, "active": False},
                {"name": "ApexCatch", "alpha": 3.2, "beta": 2.2, "pulls": 3, "hits": 2, "active": False},
            ],
            "wall_fitness_history": [0.42, 0.50, 0.48, 0.63, 0.71, 0.69, 0.84, 0.79],
            "wall_genome": {
                "range_mult": 1.14,
                "telegraph_scale": 0.91,
                "combo_weight": 1.32,
                "lead_time": 0.21,
            },
            "fuzzy": {
                "mode": "INTERCEPT",
                "mu_land": 0.78,
                "mu_air": 0.64,
                "mu_near": 0.88,
                "disrupt": 0.72,
            },
            "stair_visits": [12, 6, 21, 4, 7],
            "kalman": {
                "vx": 185.0,
                "vy": -240.0,
                "has_landing": True,
                "ttl": 0.44,
                "gain_pos": 0.41,
                "innovation_px": 9.5,
            },
        }
    )

    overlay.update((-1, -1))
    overlay.render_card(canvas, full_director, assets)  # type: ignore[arg-type]
    assert overlay.active_tab == "live"
    assert overlay.panel_rect.top >= 52  # clears top HUD bar
    assert overlay.panel_rect.right <= VIEWPORT_W
    assert overlay.panel_rect.bottom <= VIEWPORT_H
    assert overlay.bot_btn.rect.bottom <= overlay.panel_rect.bottom
    assert overlay.replan_btn.rect.bottom <= overlay.panel_rect.bottom

    # Smart auto-anchor flips to top-left when an exit portal sits in upper-right quadrant
    ur_portal_director = SimpleNamespace(
        exit_portals=[SimpleNamespace(position=Vec2(1140.0, 220.0))],
        stairs=[],
        get_debug_telemetry=full_director.get_debug_telemetry,
    )
    overlay.render_card(canvas, ur_portal_director, assets)  # type: ignore[arg-type]
    assert overlay.panel_rect.left == 14

    # Reset to top-right when portal is lower
    overlay.render_card(canvas, full_director, assets)  # type: ignore[arg-type]
    assert overlay.panel_rect.right == VIEWPORT_W - 14

    agent_pos = overlay._tab_agents_rect.center
    event = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=agent_pos)
    assert overlay.handle_event(event, agent_pos)
    assert overlay.active_tab == "agents"
    overlay.render_card(canvas, full_director, assets)  # type: ignore[arg-type]
    assert overlay.panel_rect.bottom <= VIEWPORT_H

    # Switch to Charts tab and exercise all 4 sub-tabs + hover crosshairs/tooltips
    ch_pos = overlay._tab_charts_rect.center
    ch_down = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=ch_pos)
    assert overlay.handle_event(ch_down, ch_pos) is True
    assert overlay.active_tab == "charts"
    overlay.render_card(canvas, full_director, assets)  # type: ignore[arg-type]
    assert overlay.panel_rect.bottom <= VIEWPORT_H

    for sub in ("spikes", "walls", "platform", "stairs"):
        sr = overlay._subtab_rects[sub]
        sd = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=sr.center)
        assert overlay.handle_event(sd, sr.center) is True
        assert overlay.detail_subtab == sub
        overlay.render_card(canvas, full_director, assets)  # type: ignore[arg-type]
        if sub == "walls" and overlay._spark_rect.w > 10:
            overlay.update(overlay._spark_rect.center)
            overlay.render_card(canvas, full_director, assets)  # type: ignore[arg-type]
        if sub == "stairs" and overlay._stair_bar_rects:
            overlay.update(overlay._stair_bar_rects[2].center)
            overlay.render_card(canvas, full_director, assets)  # type: ignore[arg-type]

    # Button clicks work
    down = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=overlay.bot_btn.rect.center)
    up = pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=overlay.bot_btn.rect.center)
    assert overlay.handle_event(down, overlay.bot_btn.rect.center) is True
    assert overlay.handle_event(up, overlay.bot_btn.rect.center) is True
    assert toggled is True

    rdown = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=overlay.replan_btn.rect.center)
    rup = pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=overlay.replan_btn.rect.center)
    assert overlay.handle_event(rdown, overlay.replan_btn.rect.center) is True
    assert overlay.handle_event(rup, overlay.replan_btn.rect.center) is True
    assert replanned is True

    # Close (x) button disables AI telemetry cleanly
    cpos = overlay._close_rect.center
    cdown = pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=cpos)
    assert overlay.handle_event(cdown, cpos) is True
    assert gs.ai_debug_enabled is False
    gs.set_ai_debug_enabled(True)

    # Minimal fallback telemetry dict renders cleanly on both tabs
    gs.set_bot_player_enabled(False)
    minimal_director = SimpleNamespace(get_debug_telemetry=lambda: {"path_verified": False})
    overlay.active_tab = "live"
    overlay.update((-1, -1))
    overlay.render_card(canvas, minimal_director, assets)  # type: ignore[arg-type]
    assert overlay.panel_rect.bottom <= VIEWPORT_H
    overlay.active_tab = "charts"
    overlay.detail_subtab = "walls"
    overlay.render_card(canvas, minimal_director, assets)  # type: ignore[arg-type]
    assert overlay.panel_rect.bottom <= VIEWPORT_H

    # High (>1.0) GA wall fitness is NOT clamped to 1.0, and strategy badge trims on word boundary
    assert overlay._short_strategy_label("PIT-BAIT AMBUSH") == "PIT-BAIT"
    norm_hi = overlay._normalize_fitness_history({"wall_fitness_history": [0.50, 0.92, 1.48]})
    assert norm_hi[-1] == 1.48
    hi_director = SimpleNamespace(
        get_debug_telemetry=lambda: {
            "strategy": "PIT-BAIT AMBUSH",
            "wall_gen": 4,
            "wall_fit": 1.48,
            "wall_fitness_history": [0.50, 0.92, 1.48],
            "fuzzy": {"mode": "DISRUPT", "mu_land": 0.6, "mu_air": 0.5, "mu_near": 0.8, "disrupt": 0.38},
        }
    )
    overlay.render_card(canvas, hi_director, assets)  # type: ignore[arg-type]
    assert overlay.panel_rect.bottom <= VIEWPORT_H


def test_hud_ai_toggle_intro_bottom_and_stage1_control_strip() -> None:
    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    gs.current_level = 1
    gs.stage_intro_pending = True

    ai_toggles = 0

    def _toggle_ai() -> None:
        nonlocal ai_toggles
        ai_toggles += 1
        gs.set_ai_debug_enabled(not gs.ai_debug_enabled)

    hud = GameHUD(gs, on_pause=lambda: None, on_toggle_ai_debug=_toggle_ai)
    assert hud.is_intro_active is True
    assert hud.ai_toggle_btn.rect.right < hud.pause_btn.rect.left

    # Render intro card -> must sit bottom-center, never overlapping top half
    hud.render(canvas, assets)
    assert hud.intro_rect.y == VIEWPORT_H - 134
    assert hud.intro_rect.bottom <= VIEWPORT_H

    # Clicking AI pill invokes callback and toggles highlight state
    apos = hud.ai_toggle_btn.rect.center
    assert hud.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=apos), apos) is True
    assert hud.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=apos), apos) is True
    assert ai_toggles == 1
    assert gs.ai_debug_enabled is True
    hud.render(canvas, assets)

    # AI pill dynamically follows rebound ai_debug key (e.g. F12) without overlapping Pause
    gs.key_bindings["ai_debug"] = pygame.K_F12
    hud.render(canvas, assets)
    assert hud.ai_toggle_btn.text == "AI (F12)"
    assert hud.ai_toggle_btn.rect.right < hud.pause_btn.rect.left

    # First dismiss hides intro card and reveals Stage 1 control strip
    hud.update(1.0 / 60.0, (-1, -1), dismiss_pressed=True)
    assert hud.is_intro_active is False
    assert hud._controls_strip_alpha == 1.0
    hud.render(canvas, assets)

    # After brief grace period, moving/jumping fades out Stage 1 control strip
    for _ in range(20):
        hud.update(1.0 / 60.0, (-1, -1), dismiss_pressed=False)
    hud.update(1.0 / 60.0, (-1, -1), dismiss_pressed=True)
    for _ in range(60):
        hud.update(1.0 / 60.0, (-1, -1), dismiss_pressed=False)
        hud.render(canvas, assets)
    assert hud._controls_strip_alpha == 0.0

    # Stage 2 does not display Stage 1 control strip
    gs.current_level = 2
    hud.update(1.0 / 60.0, (-1, -1), dismiss_pressed=False)
    hud.render(canvas, assets)
    hud.cleanup()


def test_settings_modal_reset_ai_memory_separate_from_progress() -> None:
    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    dummy_audio = SimpleNamespace(play_sfx=lambda _name: None)

    ai_resets = 0
    progress_resets = 0

    def _fake_reset_ai() -> None:
        nonlocal ai_resets
        ai_resets += 1

    def _fake_reset_progress() -> None:
        nonlocal progress_resets
        progress_resets += 1

    gs.reset_ai_memory = _fake_reset_ai  # type: ignore[attr-defined]
    gs.reset_all_progress = _fake_reset_progress  # type: ignore[method-assign]

    for allow_reset in (True, False):
        modal = SettingsModal(gs, dummy_audio, allow_reset=allow_reset)
        modal.open()
        assert modal.is_open is True
        modal.render(canvas, assets)
        assert modal.reset_ai_btn.rect.bottom < modal.set_rect.bottom
        if allow_reset:
            assert modal.reset_ai_btn.rect.bottom < modal.reset_btn.rect.top

        pos = modal.reset_ai_btn.rect.center
        assert modal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos), pos) is True
        assert modal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos), pos) is True
        assert modal._ai_reset_status != ""
        modal.render(canvas, assets)

    assert ai_resets == 2
    assert progress_resets == 0


def test_settings_fullscreen_toggle_and_esc_close() -> None:
    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    dummy_audio = SimpleNamespace(play_sfx=lambda _name: None)

    fs_state = {"on": False}

    def _toggle_fs() -> None:
        fs_state["on"] = not fs_state["on"]

    modal = SettingsModal(
        gs,
        dummy_audio,
        allow_reset=True,
        on_toggle_fullscreen=_toggle_fs,
        get_fullscreen=lambda: fs_state["on"],
    )
    modal.open()
    modal.render(canvas, assets)
    assert modal.set_fullscreen_btn.text == "Windowed"

    fpos = modal.set_fullscreen_btn.rect.center
    assert modal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=fpos), fpos) is True
    assert modal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=fpos), fpos) is True
    assert fs_state["on"] is True
    assert modal.set_fullscreen_btn.text == "Fullscreen"

    esc = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE)
    assert modal.handle_event(esc, (0, 0)) is True
    assert modal.is_open is False


def test_title_screen_keyboard_mouse_navigation_and_render() -> None:
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    ts = app.title_screen

    # Advance intro past fade/stagger
    for _ in range(120):
        ts.update(1.0 / 60.0, (640, 360))
    app.render_to_canvas()

    labels = ts.menu_labels()
    assert labels[0] == "PLAY"
    stage_idx = labels.index("STAGES")
    for _ in range(stage_idx):
        assert ts.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (640, 360)) is True
    assert ts._selected == stage_idx

    # Enter opens Level Select; Esc closes it
    assert ts.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (640, 360)) is True
    assert ts.level_select.visible is True
    assert ts.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE), (640, 360)) is True
    assert ts.level_select.visible is False

    # Mouse hover + click opens Settings modal
    set_idx = labels.index("SETTINGS")
    spos = ts.item_rect(set_idx).center
    ts.handle_event(pygame.event.Event(pygame.MOUSEMOTION, pos=spos), spos)
    assert ts._selected == set_idx
    assert ts.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=spos), spos) is True
    assert ts.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=spos), spos) is True
    assert ts.settings_modal.is_open is True
    assert ts.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE), spos) is True
    assert ts.settings_modal.is_open is False

    # Continue variant after progressing
    app.game_state.unlocked_level = 3
    ts.refresh()
    assert ts.menu_labels()[0] == "CONTINUE"
    app.render_to_canvas()


def test_keyboard_nav_level_select_pause_clear_victory() -> None:
    from trust_issues.ui.screens import LevelClearScreen, LevelSelectModal, PauseOverlay, VictoryScreen

    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    gs.unlocked_level = 5
    dummy_audio = SimpleNamespace(play_sfx=lambda *_a, **_k: None)

    picked: list[int] = []
    ls = LevelSelectModal(gs, dummy_audio, on_select_level=picked.append)  # type: ignore[arg-type]
    ls.open()
    assert ls._focus_idx == 4  # unlocked_level - 1
    assert ls._stage_buttons[4][1].focused is True
    ls.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP), (0, 0))
    assert ls._focus_idx == 1
    ls.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT), (0, 0))
    assert ls._focus_idx == 0
    ls.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT), (0, 0))
    assert ls._focus_idx == 1
    ls.render(canvas, assets)
    ls.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (0, 0))
    assert picked == [2]
    assert ls.visible is False

    # PauseOverlay keyboard nav + Left/Right AI<->Bot toggle
    actions: list[str] = []
    po = PauseOverlay(
        gs,
        dummy_audio,  # type: ignore[arg-type]
        on_resume=lambda: actions.append("resume"),
        on_restart=lambda: actions.append("restart"),
        on_select_level=lambda _l: None,
        on_main_menu=lambda: actions.append("menu"),
    )
    po.open()
    assert po._focus_idx == 0 and po.resume_btn.focused is True
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    assert po._focus_idx == 1 and po.restart_btn.focused is True
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    assert po._focus_idx == 3  # ai_btn
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT), (0, 0))
    assert po._focus_idx == 4  # bot_btn
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (0, 0))
    assert gs.bot_player_enabled is True
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP), (0, 0))
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP), (0, 0))
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_UP), (0, 0))
    po.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (0, 0))
    assert actions == ["resume"]
    po.render(canvas, assets)

    # LevelClearScreen keyboard nav
    lc_actions: list[str] = []
    lc = LevelClearScreen(
        gs,
        dummy_audio,  # type: ignore[arg-type]
        on_next=lambda: lc_actions.append("next"),
        on_replay=lambda: lc_actions.append("replay"),
        on_main_menu=lambda: lc_actions.append("menu"),
    )
    lc.start_stats_animation()
    assert lc._focus_idx == 0 and lc.next_btn.focused is True
    lc.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT), (0, 0))
    assert lc._focus_idx == 1 and lc.replay_btn.focused is True
    lc.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE), (0, 0))
    assert lc_actions == ["replay"]
    lc.render(canvas, assets)

    # VictoryScreen keyboard nav
    vs_actions: list[str] = []
    vs = VictoryScreen(
        gs,
        dummy_audio,  # type: ignore[arg-type]
        on_play_again=lambda: vs_actions.append("again"),
        on_select_level=lambda _l: None,
        on_main_menu=lambda: vs_actions.append("menu"),
    )
    vs.start_stats_animation()
    assert vs._focus_idx == 0 and vs.again_btn.focused is True
    vs.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT), (0, 0))
    assert vs._focus_idx == 2 and vs.menu_btn.focused is True
    vs.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (0, 0))
    assert vs_actions == ["menu"]
    vs.render(canvas, assets)


def test_dynamic_labels_victory_sentinels_and_reduce_flash_setting() -> None:
    from trust_issues.ui.screens import StoryIntroScreen, VictoryScreen

    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    storage = LocalStorage(persist=False)
    gs = GameState(storage=storage)
    dummy_audio = SimpleNamespace(play_sfx=lambda *_a, **_k: None)

    # Dynamic bot_toggle key in AIDebugOverlay
    gs.set_ai_debug_enabled(True)
    gs.key_bindings["bot_toggle"] = pygame.K_v
    overlay = AIDebugOverlay(gs, on_bot_toggle=lambda: None, on_replan=lambda: None)
    overlay.update((-1, -1))
    assert overlay.bot_btn.text == "Bot: OFF (V)"
    gs.set_bot_player_enabled(True)
    overlay.update((-1, -1))
    assert overlay.bot_btn.text == "Bot: ON (V)"

    # Close rect enlarged to 28x28 and Analytics panel taller to avoid axis overlap
    fake_dir = SimpleNamespace(get_debug_telemetry=lambda: {"path_verified": True})
    overlay.active_tab = "charts"
    overlay.render_card(canvas, fake_dir, assets)  # type: ignore[arg-type]
    assert overlay._close_rect.w == 28 and overlay._close_rect.h == 28
    assert overlay.panel_rect.h == 342

    # StoryIntroScreen page 3 renders rebound dash key cleanly
    gs.key_bindings["dash"] = pygame.K_e
    story = StoryIntroScreen(gs, dummy_audio, on_finish=lambda: None)  # type: ignore[arg-type]
    story.show_beat(2)
    story.render(canvas, assets)

    # VictoryScreen captures rendered strings: no "15" gears and no "-1" sentinel
    captured_texts: list[str] = []
    orig_get_font = assets.get_font

    class _FontSpy:
        def __init__(self, real: pygame.font.Font) -> None:
            self._real = real

        def render(self, text: str, antialias: bool, color: object) -> pygame.Surface:
            captured_texts.append(text)
            return self._real.render(text, antialias, color)  # type: ignore[arg-type]

        def size(self, text: str) -> tuple[int, int]:
            return self._real.size(text)

    assets.get_font = lambda kind, sz: _FontSpy(orig_get_font(kind, sz))  # type: ignore[method-assign]
    vs = VictoryScreen(
        gs,
        dummy_audio,  # type: ignore[arg-type]
        on_play_again=lambda: None,
        on_select_level=lambda _l: None,
        on_main_menu=lambda: None,
    )
    vs.render(canvas, assets)
    joined = " ".join(captured_texts)
    assert "18" in joined
    assert "/15" not in joined
    assert "Best Stage: -1" not in joined
    assert "-1 Deaths" not in joined
    assert "--/3" in joined
    assets.get_font = orig_get_font  # type: ignore[method-assign]

    # Reduce Flash toggle updates GameState & persists in storage
    modal = SettingsModal(gs, dummy_audio, allow_reset=True)
    modal.open()
    assert gs.reduce_flash_enabled is False
    assert modal.set_reduce_flash_btn.text == "Off"
    pos = modal.set_reduce_flash_btn.rect.center
    modal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos), pos)
    modal.handle_event(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=pos), pos)
    assert gs.reduce_flash_enabled is True
    assert modal.set_reduce_flash_btn.text == "On"
    gs_reloaded = GameState(storage=storage)
    assert gs_reloaded.reduce_flash_enabled is True


def test_settings_and_controls_keyboard_navigation() -> None:
    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    gs.set_game_sound_volume(0.5)
    gs.set_music_volume(0.5)
    dummy_audio = SimpleNamespace(play_sfx=lambda *_a, **_k: None)

    modal = SettingsModal(gs, dummy_audio, allow_reset=True)
    modal.open()
    # Focus starts on "sound" slider; Left/Right adjusts by 0.10
    assert modal._set_rows[modal._set_focus_idx] == "sound"
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT), (0, 0))
    assert abs(gs.game_sound_volume - 0.6) < 1e-4
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT), (0, 0))
    assert abs(gs.game_sound_volume - 0.5) < 1e-4
    modal.render(canvas, assets)

    # Down to "music" -> Right adjusts music volume
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    assert modal._set_rows[modal._set_focus_idx] == "music"
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT), (0, 0))
    assert abs(gs.music_volume - 0.6) < 1e-4

    # Down to "reduce_flash" (sound->music->fullscreen->shake->reduce_flash)
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    assert modal._set_rows[modal._set_focus_idx] == "reduce_flash"
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (0, 0))
    assert gs.reduce_flash_enabled is True
    modal.render(canvas, assets)

    # Open Controls sub-modal via keyboard & verify Esc cancels listening without closing
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DOWN), (0, 0))
    assert modal._set_rows[modal._set_focus_idx] == "controls"
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (0, 0))
    assert modal._controls_open is True
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN), (0, 0))
    assert modal._listening_action == modal._ctrl_rows[0]
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE), (0, 0))
    assert modal._listening_action is None
    assert modal._controls_open is True
    modal.render(canvas, assets)

    # Esc now returns to Settings modal cleanly
    modal.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE), (0, 0))
    assert modal._controls_open is False
    assert modal._settings_open is True


def test_story_pip_nav_and_phase3_screens_render() -> None:
    from trust_issues.ui.screens import LevelClearScreen, PauseOverlay, StoryIntroScreen, VictoryScreen

    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    gs.current_level = 1
    gs.last_level_rating_gears = ["bronze", "silver"]
    gs.last_level_gear_count = 3
    gs.last_level_new_record = True
    dummy_audio = SimpleNamespace(play_sfx=lambda *_a, **_k: None)

    story = StoryIntroScreen(gs, dummy_audio, on_finish=lambda: None)  # type: ignore[arg-type]
    story.update(0.3, (0, 0))
    story.render(canvas, assets)
    assert len(story._pip_rects) == 4
    # Click pip 2 (index 2) to jump directly
    p2 = story._pip_rects[2].center
    assert story.handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=p2), p2) is True
    assert story._beat_idx == 2
    assert story.prev_btn.visible is True
    # Left arrow steps back to beat 1
    assert story.handle_event(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT), (0, 0)) is True
    assert story._beat_idx == 1
    story.update(0.3, (0, 0))
    story.render(canvas, assets)

    # Pause blade, LevelClear 2-column showcase, Victory diorama all render cleanly
    po = PauseOverlay(
        gs,
        dummy_audio,  # type: ignore[arg-type]
        on_resume=lambda: None,
        on_restart=lambda: None,
        on_select_level=lambda _l: None,
        on_main_menu=lambda: None,
    )
    po.open()
    po.update((0, 0), 0.3)
    po.render(canvas, assets)

    lc = LevelClearScreen(gs, dummy_audio, lambda: None, lambda: None, lambda: None)  # type: ignore[arg-type]
    lc.start_stats_animation()
    lc.update((0, 0), 1.5)
    lc.render(canvas, assets)

    vs = VictoryScreen(gs, dummy_audio, lambda: None, lambda _l: None, lambda: None)  # type: ignore[arg-type]
    vs.start_stats_animation()
    vs.update((0, 0), 1.5)
    vs.render(canvas, assets)


def test_hud_gear_count_tracks_current_attempt_not_lifetime_banked() -> None:
    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    assets = AssetManager(headless=True)
    gs = GameState(storage=LocalStorage(persist=False))
    gs.level_stats["4"]["gears"] = ["g4_1", "g4_2", "g4_3"]
    gs.begin_level(4)
    assert gs.get_current_attempt_gear_count() == 0

    hud = GameHUD(gs, on_pause=lambda: None)
    captured: list[str] = []
    orig_get_font = assets.get_font

    class _FontSpy:
        def __init__(self, real: pygame.font.Font) -> None:
            self._real = real

        def render(self, text: str, antialias: bool, color: object) -> pygame.Surface:
            captured.append(text)
            return self._real.render(text, antialias, color)  # type: ignore[arg-type]

        def size(self, text: str) -> tuple[int, int]:
            return self._real.size(text)

    assets.get_font = lambda kind, sz: _FontSpy(orig_get_font(kind, sz))  # type: ignore[method-assign]
    try:
        hud.render(canvas, assets)
        assert "0/3" in captured
        assert "3/3" not in captured

        captured.clear()
        gs.collect_temp_gear("g4_1")
        hud.render(canvas, assets)
        assert "1/3" in captured

        captured.clear()
        gs.clear_temp_gears()
        hud.render(canvas, assets)
        assert "0/3" in captured
    finally:
        assets.get_font = orig_get_font  # type: ignore[method-assign]
        hud.cleanup()

    assert gs.get_total_banked_gears() == 3


def test_shatter_transition_half_res_phases_and_reduce_flash() -> None:
    from trust_issues.ui.shatter import ShatterTransition

    pygame.init()
    canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    old_s = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    old_s.fill((40, 50, 70))
    new_s = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
    new_s.fill((30, 80, 60))

    swapped = False
    done = False

    def _swap() -> pygame.Surface:
        nonlocal swapped
        swapped = True
        return new_s

    def _done() -> None:
        nonlocal done
        done = True

    sh = ShatterTransition()
    sh.start(old_s, on_swap=_swap, on_done=_done, play_sound=False, reduce_flash=True)
    assert sh.active is True
    assert sh.covers_screen is True
    assert len(sh._shards) == 16
    assert sh._flash_alpha <= 0.17

    saw_just_swapped = False
    saw_glue = False
    saw_fade = False
    for _ in range(90):
        sh.update(1.0 / 60.0)
        if sh._just_swapped:
            saw_just_swapped = True
            assert sh._phase == "glue"
            assert sh._t == 0.0
        if sh._phase == "glue":
            saw_glue = True
            assert sh.covers_screen is True
        if sh._phase == "fade":
            saw_fade = True
            assert sh.covers_screen is False
            assert sh._flash_alpha <= 0.11
        sh.render(canvas)
        if not sh.active:
            break

    assert swapped is True
    assert saw_just_swapped is True
    assert saw_glue is True
    assert saw_fade is True
    assert done is True
    assert sh.active is False


def test_respawn_with_shatter_non_headless_path_completes_cleanly() -> None:
    app = TrustIssuesApp(headless=True, storage=LocalStorage(persist=False))
    app.load_level(1, use_shatter=False)
    app.headless = False
    try:
        called = False

        def _fake_respawn() -> None:
            nonlocal called
            called = True
            assert app.director is not None
            app.director.trigger_rewind_confusion(play_sound=False)
            app.director.player.respawn()

        app._respawn_with_shatter(_fake_respawn)
        assert app.shatter.active is True
        assert app.game_state.is_transitioning is True

        for _ in range(100):
            app.step(1.0 / 60.0)
            app.render_to_canvas()
            if not app.shatter.active:
                break

        assert called is True
        assert app.shatter.active is False
        assert app.game_state.is_transitioning is False
    finally:
        app.headless = True







