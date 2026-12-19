"""Headless Pygame UI smoke tests for Title, Story, Play+Debug+Pause, and Victory screens."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from trust_issues.app import TrustIssuesApp
from trust_issues.audio import SFX_FILES
from trust_issues.config import VIEWPORT_H, VIEWPORT_W
from trust_issues.math_utils import Vec2
from trust_issues.storage import LocalStorage
from trust_issues.ui import PortalZoomTransition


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

