"""Main Pygame application controller tying screens, gameplay, HUD, and transitions together."""

from __future__ import annotations

import random
import sys
from collections.abc import Callable
from pathlib import Path

import pygame

from .assets import AssetManager
from .audio import AudioManager
from .config import FIXED_DT, FPS, VIEWPORT_H, VIEWPORT_W
from .director import TrapDirector
from .game_state import GameState
from .math_utils import Vec2
from .storage import LocalStorage
from .ui import (
    AIDebugOverlay,
    GameHUD,
    LevelClearScreen,
    PauseOverlay,
    PortalZoomTransition,
    ShatterTransition,
    StoryIntroScreen,
    TitleScreen,
    VictoryScreen,
)


def _enable_windows_dpi_awareness() -> None:
    """Prevent Windows 125%/150% DPI scaling from pushing the titlebar off-screen."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            ctypes.windll.user32.SetProcessDPIAware()
    except (ImportError, OSError):
        pass


class TrustIssuesApp:
    """Interactive and headless game application for Trust-Issues."""

    def __init__(
        self,
        headless: bool = False,
        start_level: int | None = None,
        bot_enabled: bool = False,
        storage: LocalStorage | None = None,
        neural_bot: bool = False,
        rl_bot: bool = False,
        imitation_bot: bool = False,
        rl_directory: Path | None = None,
        layout_seed: int | None = None,
    ) -> None:
        self.headless = headless
        self.neural_bot = neural_bot
        self.rl_bot = rl_bot
        self.imitation_bot = imitation_bot
        self.rl_directory = rl_directory
        self.layout_seed = layout_seed
        if layout_seed is not None:
            random.seed(layout_seed)
        self.is_fullscreen: bool = False
        if not headless:
            _enable_windows_dpi_awareness()
        if not pygame.get_init():
            pygame.init()
        if not pygame.font.get_init():
            pygame.font.init()

        if headless:
            self.window: pygame.Surface | None = None
            self.canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
        else:
            info = pygame.display.Info()
            max_w = max(640, int(info.current_w) - 40)
            max_h = max(360, int(info.current_h) - 84)
            scale = min(1.0, max_w / VIEWPORT_W, max_h / VIEWPORT_H)
            win_w = max(640, int(round(VIEWPORT_W * scale)))
            win_h = max(360, int(round(VIEWPORT_H * scale)))
            self._windowed_size = (win_w, win_h)
            self._set_display_mode(fullscreen=True)
            self.canvas = pygame.Surface((VIEWPORT_W, VIEWPORT_H))

        self.assets = AssetManager(headless=headless)
        self.audio = AudioManager(headless=headless)
        self.game_state = GameState(storage=storage, audio=self.audio)
        self.shatter = ShatterTransition(audio=self.audio)
        self.zoom_transition = PortalZoomTransition(audio=self.audio)

        self.mode: str = "title"  # "title" | "story" | "play" | "level_clear" | "victory"
        self.paused: bool = False
        self.running: bool = True

        self.director: TrapDirector | None = None
        self.hud: GameHUD | None = None
        self.debug_overlay = AIDebugOverlay(
            self.game_state,
            on_bot_toggle=self._toggle_bot,
            on_replan=self._replan_current,
        )
        self.pause_overlay = PauseOverlay(
            self.game_state,
            self.audio,
            on_resume=self._resume_play,
            on_restart=self._restart_stage,
            on_select_level=self._start_level_from_select,
            on_main_menu=self.go_to_title,
            on_toggle_fullscreen=self.toggle_fullscreen,
            get_fullscreen=lambda: self.is_fullscreen,
        )
        self.title_screen = TitleScreen(
            self.game_state,
            self.audio,
            on_play_new=self._start_new_run,
            on_continue=self._continue_run,
            on_select_level=self._start_level_from_select,
            on_story=self._open_story_from_title,
            on_exit=self._quit_game,
            on_toggle_fullscreen=self.toggle_fullscreen,
            get_fullscreen=lambda: self.is_fullscreen,
        )
        self.story_screen = StoryIntroScreen(
            self.game_state,
            self.audio,
            on_finish=self._finish_story,
        )
        self.victory_screen = VictoryScreen(
            self.game_state,
            self.audio,
            on_play_again=lambda: self._start_new_run(play_story=False),
            on_select_level=self._start_level_from_select,
            on_main_menu=self.go_to_title,
        )
        self.level_clear_screen = LevelClearScreen(
            self.game_state,
            self.audio,
            on_next=self._next_level,
            on_replay=self._replay_stage,
            on_main_menu=self.go_to_title,
        )

        self._prev_jump_held: bool = False
        self._prev_dash_held: bool = False
        self._latched_jump_pressed: bool = False
        self._latched_jump_released: bool = False
        self._latched_dash_pressed: bool = False

        self.game_state.on_bot_toggled.append(self._sync_bot)
        if bot_enabled or neural_bot or rl_bot or imitation_bot:
            self.game_state.set_bot_player_enabled(True)
        if start_level is not None:
            self._start_level_from_select(start_level)

    def _clear_input_latches(self) -> None:
        self._latched_jump_pressed = False
        self._latched_jump_released = False
        self._latched_dash_pressed = False

    def _jump_keys(self) -> tuple[int, ...]:
        kb = self.game_state.key_bindings
        primary = kb["jump"]
        if primary == pygame.K_SPACE:
            return (primary, pygame.K_w, pygame.K_UP)
        return (primary,)

    def _dash_keys(self) -> tuple[int, ...]:
        kb = self.game_state.key_bindings
        primary = kb["dash"]
        if primary == pygame.K_LSHIFT:
            return (primary, pygame.K_RSHIFT, pygame.K_k, pygame.K_x)
        return (primary,)

    def _create_hud(self) -> GameHUD:
        try:
            return GameHUD(
                self.game_state,
                on_pause=self._open_pause,
                on_toggle_ai_debug=self._toggle_ai_debug,
            )
        except TypeError:
            return GameHUD(
                self.game_state,
                on_pause=self._open_pause,
            )

    # ------------------------------------------------------------------
    # NAVIGATION & ACTIONS
    # ------------------------------------------------------------------
    def go_to_title(self) -> None:
        self.game_state.is_running_timer = False
        self.game_state.stage_intro_active = False
        self.paused = False
        self.pause_overlay.visible = False
        self._clear_input_latches()
        if self.hud is not None:
            self.hud.cleanup()
            self.hud = None
        self.director = None
        self.mode = "title"
        self.title_screen.refresh()

    def _quit_game(self) -> None:
        self.running = False

    def toggle_fullscreen(self) -> None:
        """Toggle between native fullscreen and resizable windowed mode (safe headless)."""
        if self.headless:
            self.is_fullscreen = not self.is_fullscreen
            return
        if not self.is_fullscreen and self.window is not None:
            self._windowed_size = self.window.get_size()
        self._set_display_mode(fullscreen=not self.is_fullscreen)

    def _set_display_mode(self, *, fullscreen: bool) -> None:
        if fullscreen:
            try:
                self.window = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            except pygame.error:
                fullscreen = False
        if not fullscreen:
            self.window = pygame.display.set_mode(self._windowed_size, pygame.RESIZABLE)
        self.is_fullscreen = fullscreen
        pygame.display.set_caption("Trust-Issues")

    def _start_new_run(self, play_story: bool = True) -> None:
        self.game_state.prepare_new_run(play_story=play_story)
        if play_story:
            self.mode = "story"
            self.story_screen.show_beat(0)
        else:
            self.load_level(1, use_shatter=False, use_zoom_out=True)

    def _continue_run(self) -> None:
        dest, lvl = self.game_state.prepare_continue_run()
        if dest == "story":
            self.mode = "story"
            self.story_screen.show_beat(0)
        else:
            self.load_level(lvl, use_shatter=False, use_zoom_out=True)

    def _open_story_from_title(self) -> None:
        self.game_state.is_running_timer = False
        self.game_state.story_return_to_title = True
        self.mode = "story"
        self.story_screen.show_beat(0)

    def _finish_story(self) -> None:
        if self.game_state.story_return_to_title:
            self.go_to_title()
        else:
            self.game_state.is_running_timer = True
            self.game_state.stage_intro_pending = True
            self.load_level(1, use_shatter=False, use_zoom_out=True)

    def _start_level_from_select(self, lvl: int) -> None:
        target = self.game_state.prepare_level_from_select(lvl)
        self.load_level(target, use_shatter=False, use_zoom_out=True)

    def _restart_stage(self) -> None:
        self._replay_stage()

    def _replay_stage(self) -> None:
        if self.game_state.is_transitioning:
            return
        self.paused = False
        self.pause_overlay.visible = False
        self.game_state.clear_temp_gears()
        self.game_state.deaths = 0
        self.game_state.elapsed_time = 0.0
        self.load_level(
            self.game_state.current_level,
            use_shatter=False,
            reset_level_stats=True,
            use_zoom_out=True,
        )

    def _next_level(self) -> None:
        self.load_level(self.game_state.current_level + 1, use_shatter=False, use_zoom_out=True)

    def _resume_play(self) -> None:
        self.paused = False
        self.pause_overlay.close()

    def _toggle_ai_debug(self) -> None:
        self.audio.play_sfx("button", 0.04, -2.0)
        self.game_state.set_ai_debug_enabled(not self.game_state.ai_debug_enabled)

    def _toggle_bot(self) -> None:
        self.audio.play_sfx("button", 0.04, -3.0)
        new_val = not self.game_state.bot_player_enabled
        self.game_state.set_bot_player_enabled(new_val)

    def _sync_bot(self, enabled: bool) -> None:
        if self.director is not None:
            self.director.on_bot_player_toggled(enabled)
        if self.hud is not None and enabled:
            self.hud.dismiss_stage_intro()
            self.game_state.stage_intro_active = False

    def _replan_current(self) -> None:
        if (
            not self.game_state.is_transitioning
            and self.director is not None
            and not self.director.player.is_dead
        ):
            self.audio.play_sfx("rewind", 0.04)
            self.director.plan_collective_ambush(False)

    def load_level(
        self,
        lvl: int,
        use_shatter: bool = True,
        reset_level_stats: bool = True,
        use_zoom_out: bool = False,
    ) -> None:
        def _swap() -> pygame.Surface:
            self.paused = False
            self.pause_overlay.visible = False
            self._clear_input_latches()
            self.game_state.begin_level(lvl, reset_level_stats=reset_level_stats)
            self.game_state.stage_intro_pending = True
            if self.hud is not None:
                self.hud.cleanup()
            policy = None
            if self.imitation_bot and lvl in (4, 6):
                from .ai.imitation import load_student

                policy = load_student(lvl)
                self.game_state.set_bot_player_enabled(True)
            elif self.imitation_bot:
                self.game_state.set_bot_player_enabled(False)
            elif self.rl_bot:
                from .ai.rl_policy import MODEL_DIR, RLPolicy

                policy = RLPolicy.load(lvl, self.rl_directory or MODEL_DIR)
            rng = random.Random(self.layout_seed) if self.layout_seed is not None else None
            self.director = TrapDirector(lvl, self.game_state, self.audio, self.assets, rng, rl_policy=policy)
            if not self.rl_bot and self.neural_bot and lvl in (1, 2, 3):
                from .ai.neural import NeuralRunner

                NeuralRunner.load().attach(self.director)
            self.director.on_respawn = self._respawn_with_shatter
            self.director.on_level_cleared.append(self._on_stage_cleared)
            self.hud = self._create_hud()
            self.game_state.stage_intro_active = bool(getattr(self.hud, "is_intro_active", False))
            self.mode = "play"
            self.render_to_canvas(include_shatter=False)
            return self.canvas.copy()

        if use_zoom_out and not self.headless:
            new_surf = _swap()
            self.game_state.is_transitioning = True
            focus = (
                self.director.player.spawn_position
                if self.director is not None
                else Vec2(VIEWPORT_W * 0.5, VIEWPORT_H * 0.5)
            )
            self.zoom_transition.start_zoom_out(
                new_surf,
                focus,
                on_done=lambda: setattr(self.game_state, "is_transitioning", False),
            )
        elif use_shatter and not self.headless:
            self.game_state.is_transitioning = True
            self.render_to_canvas()
            old_surf = self.canvas.copy()
            self.shatter.start(
                old_surf,
                on_swap=_swap,
                on_done=lambda: setattr(self.game_state, "is_transitioning", False),
                reduce_flash=bool(getattr(self.game_state, "reduce_flash_enabled", False)),
            )
        else:
            _swap()

    def _respawn_with_shatter(self, respawn: Callable[[], None]) -> None:
        if self.headless or self.director is None:
            respawn()
            return

        was_sfx_muted = self.audio.sfx_muted
        self.audio.stop_sfx()
        self.game_state.is_transitioning = True
        self.render_to_canvas()
        old_surf = self.canvas.copy()

        def _finish_respawn() -> pygame.Surface:
            respawn()
            self.render_to_canvas(include_shatter=False)
            return self.canvas.copy()

        def _finish_transition() -> None:
            self.audio.set_sfx_muted(was_sfx_muted)
            self.game_state.is_transitioning = False

        self.shatter.start(
            old_surf,
            on_swap=_finish_respawn,
            on_done=_finish_transition,
            reduce_flash=bool(getattr(self.game_state, "reduce_flash_enabled", False)),
        )
        self.audio.set_sfx_muted(True)

    def _on_stage_cleared(self) -> None:
        if self.game_state.is_transitioning:
            return
        portal_pos = (
            self.director.last_cleared_portal_pos
            if self.director is not None and self.director.last_cleared_portal_pos is not None
            else Vec2(VIEWPORT_W * 0.5, VIEWPORT_H * 0.5)
        )
        outcome = self.game_state.complete_current_level()
        if outcome == "next_level":
            def _to_level_clear() -> pygame.Surface:
                self.game_state.stage_intro_active = False
                self._clear_input_latches()
                if self.hud is not None:
                    self.hud.cleanup()
                    self.hud = None
                self.director = None
                self.mode = "level_clear"
                self.level_clear_screen.start_stats_animation()
                self.render_to_canvas(include_shatter=False)
                return self.canvas.copy()

            if self.headless:
                _to_level_clear()
            else:
                self.game_state.is_transitioning = True
                self.render_to_canvas(include_shatter=False)
                old_surf = self.canvas.copy()
                self.zoom_transition.start_zoom_in(
                    old_surf,
                    portal_pos,
                    on_swap=_to_level_clear,
                    on_done=lambda: setattr(self.game_state, "is_transitioning", False),
                )
        else:

            def _to_victory() -> pygame.Surface:
                self.game_state.stage_intro_active = False
                self._clear_input_latches()
                if self.hud is not None:
                    self.hud.cleanup()
                    self.hud = None
                self.director = None
                self.mode = "victory"
                self.victory_screen.start_stats_animation()
                self.render_to_canvas(include_shatter=False)
                return self.canvas.copy()

            if self.headless:
                _to_victory()
            else:
                self.game_state.is_transitioning = True
                self.render_to_canvas(include_shatter=False)
                old_surf = self.canvas.copy()
                self.zoom_transition.start_zoom_in(
                    old_surf,
                    portal_pos,
                    on_swap=_to_victory,
                    on_done=lambda: setattr(self.game_state, "is_transitioning", False),
                )

    def _open_pause(self) -> None:
        if self.game_state.is_transitioning or self.mode != "play":
            return
        self._clear_input_latches()
        self.paused = True
        self.pause_overlay.open()

    # ------------------------------------------------------------------
    # COORDINATE MAPPING & INPUT
    # ------------------------------------------------------------------
    def _window_to_canvas(self, pos: tuple[int, int]) -> tuple[int, int]:
        if self.window is None:
            return pos
        ww, wh = self.window.get_size()
        scale = min(ww / VIEWPORT_W, wh / VIEWPORT_H)
        dw = VIEWPORT_W * scale
        dh = VIEWPORT_H * scale
        ox = (ww - dw) * 0.5
        oy = (wh - dh) * 0.5
        if scale <= 1e-6:
            return (0, 0)
        return (int((pos[0] - ox) / scale), int((pos[1] - oy) / scale))

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.QUIT:
            self.running = False
            return

        if event.type == pygame.KEYDOWN:
            is_alt_enter = event.key == pygame.K_RETURN and bool(event.mod & pygame.KMOD_ALT)
            if event.key == pygame.K_F11 or is_alt_enter:
                self.toggle_fullscreen()
                return

        mpos = self._window_to_canvas(pygame.mouse.get_pos())
        if self.shatter.active or self.zoom_transition.active:
            self._clear_input_latches()
            return

        if self.mode == "title":
            self.title_screen.handle_event(event, mpos)
        elif self.mode == "story":
            self.story_screen.handle_event(event, mpos)
        elif self.mode == "victory":
            self.victory_screen.handle_event(event, mpos)
        elif self.mode == "level_clear":
            self.level_clear_screen.handle_event(event, mpos)
        elif self.mode == "play":
            kb = self.game_state.key_bindings
            ai_keys = (kb["ai_debug"], pygame.K_TAB) if kb["ai_debug"] == pygame.K_F3 else (kb["ai_debug"],)
            pause_keys = (kb["pause"], pygame.K_p) if kb["pause"] == pygame.K_ESCAPE else (kb["pause"],)
            if event.type == pygame.KEYDOWN:
                if event.key in ai_keys and not self.game_state.is_transitioning:
                    self._toggle_ai_debug()
                    return
                if event.key in pause_keys and not self.game_state.is_transitioning:
                    if self.paused and self.pause_overlay.settings_modal.is_open:
                        self.pause_overlay.handle_event(event, mpos)
                    elif self.paused:
                        self._resume_play()
                    else:
                        self._open_pause()
                    return
                if not self.paused and not self.game_state.is_transitioning:
                    if event.key == kb["bot_toggle"]:
                        self._toggle_bot()
                        return
                    if event.key == kb["retry"]:
                        self._restart_stage()
                        return

            if self.paused:
                self.pause_overlay.handle_event(event, mpos)
                return
            if self.hud is not None and self.hud.handle_event(event, mpos):
                return
            if self.debug_overlay.handle_event(event, mpos):
                return
            if not self.game_state.is_transitioning:
                if event.type == pygame.KEYDOWN and not getattr(event, "repeat", False):
                    if event.key in self._jump_keys():
                        self._latched_jump_pressed = True
                    elif event.key in self._dash_keys():
                        self._latched_dash_pressed = True
                elif event.type == pygame.KEYUP:
                    if event.key in self._jump_keys():
                        self._latched_jump_released = True

    def step(self, dt: float) -> None:
        mpos = self._window_to_canvas(pygame.mouse.get_pos()) if not self.headless else (0, 0)
        self.shatter.update(dt)
        self.zoom_transition.update(dt)

        if self.mode == "title":
            self.audio.set_music_duck(1.0)
            self.title_screen.update(dt, mpos)
        elif self.mode == "story":
            self.audio.set_music_duck(0.60)
            self.story_screen.update(dt, mpos)
        elif self.mode == "victory":
            self.audio.set_music_duck(1.0)
            self.victory_screen.update(mpos, dt)
        elif self.mode == "level_clear":
            self.audio.set_music_duck(1.0)
            self.level_clear_screen.update(mpos, dt)
        elif self.mode == "play":
            self.audio.set_music_duck(0.45 if self.paused else 1.0)
            self.game_state.stage_intro_active = bool(
                self.hud is not None and getattr(self.hud, "is_intro_active", False)
            )
            self.game_state.tick_timer(dt, self.paused)
            if self.paused:
                self.pause_overlay.update(mpos, dt)
                return

            keys = pygame.key.get_pressed() if not self.headless else ()
            if keys:
                # read player movement and action keys from saved key bindings
                kb = self.game_state.key_bindings
                move = 0.0
                if keys[kb["move_left"]] or (kb["move_left"] == pygame.K_a and keys[pygame.K_LEFT]):
                    move -= 1.0
                if keys[kb["move_right"]] or (kb["move_right"] == pygame.K_d and keys[pygame.K_RIGHT]):
                    move += 1.0
                jump_held = bool(any(keys[k] for k in self._jump_keys()))
                dash_held = bool(any(keys[k] for k in self._dash_keys()))
            else:
                move = 0.0
                jump_held = False
                dash_held = False

            edge_jump_pressed = jump_held and not self._prev_jump_held
            edge_jump_released = (not jump_held) and self._prev_jump_held
            edge_dash_pressed = dash_held and not self._prev_dash_held
            self._prev_jump_held = jump_held
            self._prev_dash_held = dash_held

            jump_just_pressed = self._latched_jump_pressed or edge_jump_pressed
            jump_just_released = self._latched_jump_released or edge_jump_released
            dash_just_pressed = self._latched_dash_pressed or edge_dash_pressed

            if self.director is not None and not self.shatter.active and not self.zoom_transition.active:
                hitstop = float(getattr(self.director, "hitstop_timer", 0.0)) if not self.headless else 0.0
                if hitstop > 0.0:
                    self.director.hitstop_timer = max(0.0, hitstop - dt)
                    tick_fx = getattr(self.director, "tick_realtime_fx", None)
                    if callable(tick_fx):
                        tick_fx(dt)
                else:
                    self._clear_input_latches()
                    self.director.step(dt, move, jump_just_pressed, jump_just_released, dash_just_pressed)
            elif self.shatter.active or self.zoom_transition.active:
                self._clear_input_latches()

            if not self.shatter.active:
                if self.hud is not None:
                    dismiss = abs(move) > 0.1 or jump_just_pressed or dash_just_pressed
                    self.hud.update(dt, mpos, dismiss)
                    self.game_state.stage_intro_active = bool(getattr(self.hud, "is_intro_active", False))
                self.debug_overlay.update(mpos)

    def render_to_canvas(self, include_shatter: bool = True) -> pygame.Surface:
        if include_shatter and self.shatter.covers_screen:
            self.shatter.render(self.canvas)
            if self.director and self.director.vault_fx:
                self.director.vault_fx.pit_frame(self.canvas, self.shatter.burst_progress * 0.5)
            return self.canvas
        self.canvas.fill((20, 25, 36))
        if self.mode == "title":
            self.title_screen.render(self.canvas, self.assets)
        elif self.mode == "story":
            self.story_screen.render(self.canvas, self.assets)
        elif self.mode == "victory":
            self.victory_screen.render(self.canvas, self.assets)
        elif self.mode == "level_clear":
            self.level_clear_screen.render(self.canvas, self.assets)
        elif self.mode == "play" and self.director is not None:
            self.director.render(self.canvas)
            self.debug_overlay.render_world_vectors(self.canvas, self.director)
            if self.hud is not None:
                self.hud.render(self.canvas, self.assets)
            self.debug_overlay.render_card(self.canvas, self.director, self.assets)
            if self.paused:
                self.pause_overlay.render(self.canvas, self.assets)

        if include_shatter and self.shatter.active:
            self.shatter.render(self.canvas)
        if include_shatter and self.zoom_transition.active:
            fx = self.director.vault_fx if self.director else None
            self.zoom_transition.render(self.canvas, fx.exit_frame if fx and fx.clear else None)
        return self.canvas

    def present(self) -> None:
        if self.window is None:
            return
        self.render_to_canvas()
        ww, wh = self.window.get_size()
        if (ww, wh) == (VIEWPORT_W, VIEWPORT_H):
            self.window.blit(self.canvas, (0, 0))
        else:
            scale = min(ww / VIEWPORT_W, wh / VIEWPORT_H)
            dw = max(1, int(round(VIEWPORT_W * scale)))
            dh = max(1, int(round(VIEWPORT_H * scale)))
            scaled = pygame.transform.smoothscale(self.canvas, (dw, dh))
            self.window.fill((12, 14, 20))
            self.window.blit(scaled, ((ww - dw) // 2, (wh - dh) // 2))
        pygame.display.flip()

    def run_interactive(self) -> None:
        clock = pygame.time.Clock()
        accum = 0.0
        while self.running:
            frame_dt = min(0.05, clock.tick(FPS) / 1000.0)
            for event in pygame.event.get():
                self.handle_event(event)
            accum += frame_dt
            while accum >= FIXED_DT:
                self.step(FIXED_DT)
                accum -= FIXED_DT
            self.present()
        pygame.quit()

    def run_headless_sim(self, ticks: int = 240) -> dict[str, object]:
        """Run deterministic fixed-dt simulation without opening a display window."""
        for _ in range(ticks):
            self.step(FIXED_DT)
        telemetry = self.director.get_debug_telemetry() if self.director is not None else {}
        return {
            "mode": self.mode,
            "level": self.game_state.current_level,
            "deaths": self.game_state.deaths,
            "telemetry": telemetry,
        }
