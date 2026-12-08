"""Headless Pygame UI smoke tests for Title, Story, Play+Debug+Pause, and Victory screens."""

from __future__ import annotations

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

from trust_issues.app import TrustIssuesApp
from trust_issues.storage import LocalStorage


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
