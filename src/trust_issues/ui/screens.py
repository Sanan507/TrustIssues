"""Full UI screens & modals: TitleScreen, StoryIntroScreen, LevelSelectModal, PauseOverlay, VictoryScreen."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Callable

import pygame

from ..config import (
    CYAN_ACCENT,
    EMERALD_ACCENT,
    GEARS_PER_LEVEL,
    GOLD_ACCENT,
    NUM_LEVELS,
    PANEL_BG,
    PANEL_BORDER,
    SUBPANEL_BG,
    SUBPANEL_BORDER,
    TEXT_LIGHT,
    TEXT_MUTED,
    TOTAL_GEARS,
    VIEWPORT_H,
    VIEWPORT_W,
)
from ..math_utils import clampi
from .widgets import Button, draw_glass_panel, draw_outlined_text, wrap_text

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..audio import AudioManager
    from ..game_state import GameState


def _draw_dim_backdrop(surface: pygame.Surface, alpha: int = 165) -> None:
    dim = pygame.Surface((VIEWPORT_W, VIEWPORT_H), pygame.SRCALPHA)
    dim.fill((8, 10, 16, alpha))
    surface.blit(dim, (0, 0))


class LevelSelectModal:
    """Reusable Stage Select overlay showing all 5 stages and saved records."""

    def __init__(
        self,
        game_state: GameState,
        audio: AudioManager,
        on_select_level: Callable[[int], None],
    ) -> None:
        self.game_state = game_state
        self.audio = audio
        self.on_select_level = on_select_level
        self.visible: bool = False

        self.card_rect = pygame.Rect(150, 74, 980, 572)
        self.close_btn = Button(
            rect=pygame.Rect(self.card_rect.right - 102, self.card_rect.y + 18, 82, 34),
            text="Close",
            on_click=self.close,
            style="glass",
            font_size=14,
        )
        self._stage_buttons: list[tuple[int, Button]] = []
        self.refresh()

    def open(self) -> None:
        self.refresh()
        self.visible = True

    def close(self) -> None:
        self.audio.play_sfx("button")
        self.visible = False

    def refresh(self) -> None:
        self._stage_buttons.clear()
        card_w = 290
        card_h = 198
        gap_x = 22
        gap_y = 20
        start_x = self.card_rect.x + 32
        start_y = self.card_rect.y + 84

        for lvl in range(1, NUM_LEVELS + 1):
            idx = lvl - 1
            row = idx // 3
            col = idx % 3
            cx = start_x + col * (card_w + gap_x)
            cy = start_y + row * (card_h + gap_y)
            if row == 1:
                cx += (card_w + gap_x) // 2

            is_unlocked = lvl <= self.game_state.unlocked_level
            st = self.game_state.get_level_stat(lvl)
            is_completed = bool(st.get("completed", False))
            label = ("Replay Stage" if is_completed else "Play Stage") if is_unlocked else "Locked"
            btn = Button(
                rect=pygame.Rect(cx + 14, cy + card_h - 46, card_w - 28, 34),
                text=label,
                on_click=(lambda n=lvl: self._pick(n)),
                style="gold",
                font_size=15,
                disabled=not is_unlocked,
            )
            self._stage_buttons.append((lvl, btn))

    def _pick(self, lvl: int) -> None:
        self.audio.play_sfx("button")
        self.visible = False
        self.on_select_level(lvl)

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.visible:
            return False
        if self.close_btn.handle_event(event, mouse_pos):
            return True
        for _lvl, btn in self._stage_buttons:
            if btn.handle_event(event, mouse_pos):
                return True
        return True  # Consume clicks while modal is open

    def update(self, mouse_pos: tuple[int, int]) -> None:
        if not self.visible:
            return
        self.close_btn.update_hover(mouse_pos)
        for _lvl, btn in self._stage_buttons:
            btn.update_hover(mouse_pos)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible:
            return
        _draw_dim_backdrop(surface, 175)
        draw_glass_panel(surface, self.card_rect, PANEL_BG, PANEL_BORDER, radius=10)

        f_hdr = assets.get_font("display", 26)
        f_mono = assets.get_font("mono", 14)
        f_num = assets.get_font("display", 17)
        f_badge = assets.get_font("display", 12)
        f_title = assets.get_font("display", 18)
        f_body = assets.get_font("body", 13)
        f_btn = assets.get_font("display", 15)

        draw_outlined_text(
            surface,
            "STAGE SELECT",
            f_hdr,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.card_rect.x + 24, self.card_rect.y + 18),
        )

        gear_badge = pygame.Rect(self.card_rect.right - 256, self.card_rect.y + 18, 140, 34)
        draw_glass_panel(surface, gear_badge, (20, 25, 36, 235), (214, 173, 76, 185), radius=8)
        surface.blit(
            assets.get_scaled("sprites/golden_gear.png", 18, 18), (gear_badge.x + 10, gear_badge.y + 8)
        )
        gt = f"{self.game_state.get_total_banked_gears()} / {TOTAL_GEARS} Gears"
        surface.blit(f_mono.render(gt, True, GOLD_ACCENT), (gear_badge.x + 34, gear_badge.y + 8))
        self.close_btn.render(surface, assets.get_font("display", 14))

        ic_timer = assets.get_scaled("sprites/icon_timer.png", 16, 16)
        ic_skull = assets.get_scaled("sprites/icon_skull.png", 16, 16)
        ic_gear = assets.get_scaled("sprites/golden_gear.png", 16, 16)

        card_w = 290
        card_h = 198
        for lvl, btn in self._stage_buttons:
            idx = lvl - 1
            row = idx // 3
            col = idx % 3
            cx = self.card_rect.x + 32 + col * (card_w + 22) + (156 if row == 1 else 0)
            cy = self.card_rect.y + 84 + row * (card_h + 20)
            crect = pygame.Rect(cx, cy, card_w, card_h)

            info = self.game_state.get_level_info(lvl)
            st = self.game_state.get_level_stat(lvl)
            is_unlocked = lvl <= self.game_state.unlocked_level
            is_completed = bool(st.get("completed", False))
            best_d = int(st.get("bestDeaths", -1))
            best_t = float(st.get("bestTime", -1.0))
            gears_cnt = min(GEARS_PER_LEVEL, len(st.get("gears", [])))

            if is_completed:
                c_bg, c_br = (23, 33, 43, 245), (71, 219, 168, 230)
                badge_txt, badge_col = "CLEARED", EMERALD_ACCENT
            elif is_unlocked:
                c_bg, c_br = (23, 28, 41, 245), (224, 184, 76, 224)
                badge_txt, badge_col = "OPEN", GOLD_ACCENT
            else:
                c_bg, c_br = (18, 20, 31, 225), (66, 76, 97, 204)
                badge_txt, badge_col = "LOCKED", (143, 148, 166)

            draw_glass_panel(surface, crect, c_bg, c_br, radius=8)

            surface.blit(
                f_num.render(f"Stage {lvl}", True, GOLD_ACCENT if is_unlocked else (148, 153, 168)),
                (crect.x + 14, crect.y + 12),
            )
            bsurf = f_badge.render(badge_txt, True, badge_col)
            surface.blit(bsurf, bsurf.get_rect(topright=(crect.right - 14, crect.y + 14)))

            surface.blit(
                f_title.render(
                    str(info.get("name", "")), True, TEXT_LIGHT if is_unlocked else (148, 153, 168)
                ),
                (crect.x + 14, crect.y + 36),
            )
            surface.blit(
                f_body.render(str(info.get("subtitle", "")), True, TEXT_MUTED), (crect.x + 14, crect.y + 58)
            )

            t_str = self.game_state.format_time(best_t) if best_t >= 0.0 else "--:--"
            d_str = str(best_d) if best_d >= 0 else "--"
            stats = [
                (ic_timer, f"Best Time: {t_str}"),
                (ic_skull, f"Fewest Deaths: {d_str}"),
                (ic_gear, f"Gears: {gears_cnt} / {GEARS_PER_LEVEL}"),
            ]
            sy = crect.y + 84
            for icon, txt in stats:
                surface.blit(icon, (crect.x + 14, sy + 1))
                surface.blit(f_body.render(txt, True, (224, 222, 209)), (crect.x + 36, sy))
                sy += 21

            btn.render(surface, f_btn)


class PauseOverlay:
    """In-game Pause Menu toggled by Esc / P or HUD Pause button."""

    def __init__(
        self,
        game_state: GameState,
        audio: AudioManager,
        on_resume: Callable[[], None],
        on_restart: Callable[[], None],
        on_select_level: Callable[[int], None],
        on_main_menu: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self.audio = audio
        self.visible: bool = False
        self.level_select = LevelSelectModal(game_state, audio, self._choose_level)
        self._on_select_level = on_select_level

        self.card_rect = pygame.Rect((VIEWPORT_W - 420) // 2, 130, 420, 460)
        cx = self.card_rect.x + 28
        cw = self.card_rect.w - 56
        hw = (cw - 12) // 2

        self.resume_btn = Button(
            pygame.Rect(cx, self.card_rect.y + 130, cw, 40), "Resume", on_resume, style="gold", font_size=16
        )
        self.restart_btn = Button(
            pygame.Rect(cx, self.card_rect.y + 180, cw, 38), "Restart Stage", on_restart, style="glass"
        )
        self.levels_btn = Button(
            pygame.Rect(cx, self.card_rect.y + 228, cw, 38), "Stage Select", self._open_levels, style="glass"
        )

        self.sound_btn = Button(
            pygame.Rect(cx, self.card_rect.y + 278, hw, 36),
            "Sound: On",
            self._toggle_sound,
            style="glass",
            font_size=14,
        )
        self.shake_btn = Button(
            pygame.Rect(cx + hw + 12, self.card_rect.y + 278, hw, 36),
            "Shake: On",
            self._toggle_shake,
            style="glass",
            font_size=14,
        )

        self.ai_btn = Button(
            pygame.Rect(cx, self.card_rect.y + 324, hw, 36),
            "AI View: Off",
            self._toggle_ai,
            style="glass",
            font_size=14,
        )
        self.bot_btn = Button(
            pygame.Rect(cx + hw + 12, self.card_rect.y + 324, hw, 36),
            "Bot Player: Off",
            self._toggle_bot,
            style="glass",
            font_size=14,
        )

        self.menu_btn = Button(
            pygame.Rect(cx, self.card_rect.y + 378, cw, 38), "Main Menu", on_main_menu, style="glass"
        )

        self._buttons = [
            self.resume_btn,
            self.restart_btn,
            self.levels_btn,
            self.sound_btn,
            self.shake_btn,
            self.ai_btn,
            self.bot_btn,
            self.menu_btn,
        ]

    def open(self) -> None:
        self.visible = True
        self.level_select.visible = False
        self._refresh_labels()
        self.audio.play_sfx("button", 0.04, -2.0)

    def close(self) -> None:
        self.visible = False
        self.level_select.visible = False
        self.audio.play_sfx("button", 0.04, -2.0)

    def _open_levels(self) -> None:
        self.audio.play_sfx("button")
        self.level_select.open()

    def _choose_level(self, lvl: int) -> None:
        self.visible = False
        self._on_select_level(lvl)

    def _toggle_sound(self) -> None:
        self.game_state.set_sound_enabled(not self.game_state.sound_enabled)
        self.audio.play_sfx("button")
        self._refresh_labels()

    def _toggle_shake(self) -> None:
        self.audio.play_sfx("button")
        self.game_state.set_screen_shake_enabled(not self.game_state.screen_shake_enabled)
        self._refresh_labels()

    def _toggle_ai(self) -> None:
        self.audio.play_sfx("button")
        self.game_state.set_ai_debug_enabled(not self.game_state.ai_debug_enabled)
        self._refresh_labels()

    def _toggle_bot(self) -> None:
        self.audio.play_sfx("button")
        self.game_state.set_bot_player_enabled(not self.game_state.bot_player_enabled)
        self._refresh_labels()

    def _refresh_labels(self) -> None:
        self.sound_btn.text = "Sound: On" if self.game_state.sound_enabled else "Sound: Off"
        self.shake_btn.text = "Shake: On" if self.game_state.screen_shake_enabled else "Shake: Off"
        self.ai_btn.text = "AI View: On" if self.game_state.ai_debug_enabled else "AI View: Off"
        self.bot_btn.text = "Bot Player: On" if self.game_state.bot_player_enabled else "Bot Player: Off"
        self.ai_btn.accent = (71, 219, 250, 242) if self.game_state.ai_debug_enabled else (82, 102, 138, 224)
        self.bot_btn.accent = (
            (87, 235, 173, 242) if self.game_state.bot_player_enabled else (82, 102, 138, 224)
        )

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.visible:
            return False
        if self.level_select.visible:
            return self.level_select.handle_event(event, mouse_pos)
        for btn in self._buttons:
            if btn.handle_event(event, mouse_pos):
                return True
        return True

    def update(self, mouse_pos: tuple[int, int]) -> None:
        if not self.visible:
            return
        if self.level_select.visible:
            self.level_select.update(mouse_pos)
            return
        self._refresh_labels()
        for btn in self._buttons:
            btn.update_hover(mouse_pos)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible:
            return
        _draw_dim_backdrop(surface, 160)
        draw_glass_panel(surface, self.card_rect, PANEL_BG, PANEL_BORDER, radius=10)

        f_title = assets.get_font("display", 32)
        f_body = assets.get_font("body", 15)
        f_btn = assets.get_font("display", 15)

        draw_outlined_text(
            surface,
            "PAUSED",
            f_title,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.card_rect.centerx, self.card_rect.y + 34),
            center=True,
        )
        info = self.game_state.get_level_info(self.game_state.current_level)
        lvl_time = self.game_state.format_time(self.game_state.level_elapsed_time)
        s1 = f"Stage {self.game_state.current_level}: {info.get('name', '')}"
        s2 = f"Deaths: {self.game_state.deaths}   |   Time: {lvl_time}"
        t1 = f_body.render(s1, True, (199, 209, 224))
        t2 = f_body.render(s2, True, (199, 209, 224))
        surface.blit(t1, t1.get_rect(center=(self.card_rect.centerx, self.card_rect.y + 72)))
        surface.blit(t2, t2.get_rect(center=(self.card_rect.centerx, self.card_rect.y + 96)))

        for btn in self._buttons:
            btn.render(surface, f_btn)

        self.level_select.render(surface, assets)


class TitleScreen:
    """Main Menu featuring Play/Continue, Stage Select, Story, Controls, and Settings."""

    def __init__(
        self,
        game_state: GameState,
        audio: AudioManager,
        on_play_new: Callable[[], None],
        on_continue: Callable[[], None],
        on_select_level: Callable[[int], None],
        on_story: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self.audio = audio
        self.on_play_new = on_play_new
        self.on_continue = on_continue
        self.on_story = on_story

        self._bob_t: float = 0.0
        self._reset_armed: bool = False
        self._controls_open: bool = False
        self._settings_open: bool = False

        self.level_select = LevelSelectModal(game_state, audio, on_select_level)

        self.card_rect = pygame.Rect((VIEWPORT_W - 690) // 2, 106, 690, 508)
        self.mute_btn = Button(
            pygame.Rect(VIEWPORT_W - 140, 18, 120, 36),
            "Sound: On",
            self._toggle_mute,
            style="glass",
            font_size=14,
        )
        self.continue_btn = Button(
            pygame.Rect(self.card_rect.centerx - 210, self.card_rect.y + 292, 200, 44),
            "Continue",
            self._click_continue,
            style="gold",
            font_size=17,
        )
        self.play_btn = Button(
            pygame.Rect(self.card_rect.centerx + 10, self.card_rect.y + 292, 200, 44),
            "Play Now",
            self._click_play,
            style="gold",
            font_size=17,
        )

        sec_y = self.card_rect.y + 356
        self.stages_btn = Button(
            pygame.Rect(self.card_rect.x + 55, sec_y, 134, 38),
            "Stage Select",
            self._open_levels,
            style="glass",
            font_size=14,
        )
        self.story_btn = Button(
            pygame.Rect(self.card_rect.x + 201, sec_y, 134, 38),
            "Story",
            self._click_story,
            style="glass",
            font_size=14,
        )
        self.controls_btn = Button(
            pygame.Rect(self.card_rect.x + 347, sec_y, 134, 38),
            "Controls",
            self._open_controls,
            style="glass",
            font_size=14,
        )
        self.settings_btn = Button(
            pygame.Rect(self.card_rect.x + 493, sec_y, 134, 38),
            "Settings",
            self._open_settings,
            style="glass",
            font_size=14,
        )

        # Controls modal buttons
        self.ctrl_rect = pygame.Rect((VIEWPORT_W - 760) // 2, 130, 760, 460)
        self.ctrl_close_btn = Button(
            pygame.Rect(self.ctrl_rect.right - 102, self.ctrl_rect.y + 18, 82, 34),
            "Close",
            self._close_controls,
            style="glass",
            font_size=14,
        )

        # Settings modal buttons
        self.set_rect = pygame.Rect((VIEWPORT_W - 480) // 2, 190, 480, 340)
        self.set_close_btn = Button(
            pygame.Rect(self.set_rect.right - 102, self.set_rect.y + 18, 82, 34),
            "Close",
            self._close_settings,
            style="glass",
            font_size=14,
        )
        self.set_sound_btn = Button(
            pygame.Rect(self.set_rect.right - 118, self.set_rect.y + 92, 90, 34),
            "On",
            self._toggle_mute,
            style="glass",
            font_size=14,
        )
        self.set_shake_btn = Button(
            pygame.Rect(self.set_rect.right - 118, self.set_rect.y + 148, 90, 34),
            "On",
            self._toggle_shake,
            style="glass",
            font_size=14,
        )
        self.reset_btn = Button(
            pygame.Rect(self.set_rect.x + 28, self.set_rect.y + 236, self.set_rect.w - 56, 40),
            "Reset Saved Progress",
            self._click_reset,
            style="glass",
            accent=(219, 87, 87, 217),
            font_size=14,
        )

        self.refresh()

    def refresh(self) -> None:
        show_continue = self.game_state.has_saved_run or self.game_state.unlocked_level > 1
        self.continue_btn.visible = show_continue
        if show_continue:
            stage = (
                self.game_state.saved_level
                if self.game_state.has_saved_run
                else self.game_state.unlocked_level
            )
            self.continue_btn.text = f"Continue (Stage {stage})"
            self.continue_btn.rect.x = self.card_rect.centerx - 210
            self.play_btn.rect.x = self.card_rect.centerx + 10
            self.play_btn.text = "New Game"
        else:
            self.play_btn.rect.x = self.card_rect.centerx - 100
            self.play_btn.text = "Play Now"

        self.mute_btn.text = "Sound: On" if self.game_state.sound_enabled else "Sound: Off"
        self.set_sound_btn.text = "On" if self.game_state.sound_enabled else "Off"
        self.set_shake_btn.text = "On" if self.game_state.screen_shake_enabled else "Off"
        self.reset_btn.text = "Click Again to Confirm Reset" if self._reset_armed else "Reset Saved Progress"

    def _click_play(self) -> None:
        self.audio.play_sfx("button")
        self.on_play_new()

    def _click_continue(self) -> None:
        self.audio.play_sfx("button")
        self.on_continue()

    def _click_story(self) -> None:
        self.audio.play_sfx("button")
        self.on_story()

    def _open_levels(self) -> None:
        self.audio.play_sfx("button")
        self.level_select.open()

    def _open_controls(self) -> None:
        self.audio.play_sfx("button")
        self._controls_open = True

    def _close_controls(self) -> None:
        self.audio.play_sfx("button")
        self._controls_open = False

    def _open_settings(self) -> None:
        self.audio.play_sfx("button")
        self._reset_armed = False
        self.refresh()
        self._settings_open = True

    def _close_settings(self) -> None:
        self.audio.play_sfx("button")
        self._reset_armed = False
        self._settings_open = False

    def _toggle_mute(self) -> None:
        self.game_state.set_sound_enabled(not self.game_state.sound_enabled)
        self.audio.play_sfx("button")
        self.refresh()

    def _toggle_shake(self) -> None:
        self.audio.play_sfx("button")
        self.game_state.set_screen_shake_enabled(not self.game_state.screen_shake_enabled)
        self.refresh()

    def _click_reset(self) -> None:
        self.audio.play_sfx("button")
        if not self._reset_armed:
            self._reset_armed = True
            self.refresh()
            return
        self._reset_armed = False
        self.game_state.reset_all_progress()
        self.refresh()

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_p):
            if self.level_select.visible:
                self.level_select.visible = False
                return True
            if self._controls_open:
                self._controls_open = False
                return True
            if self._settings_open:
                self._reset_armed = False
                self._settings_open = False
                return True

        if self.level_select.visible:
            return self.level_select.handle_event(event, mouse_pos)
        if self._controls_open:
            self.ctrl_close_btn.handle_event(event, mouse_pos)
            return True
        if self._settings_open:
            for btn in (self.set_close_btn, self.set_sound_btn, self.set_shake_btn, self.reset_btn):
                if btn.handle_event(event, mouse_pos):
                    return True
            return True

        for btn in (
            self.mute_btn,
            self.continue_btn,
            self.play_btn,
            self.stages_btn,
            self.story_btn,
            self.controls_btn,
            self.settings_btn,
        ):
            if btn.handle_event(event, mouse_pos):
                return True
        return False

    def update(self, delta: float, mouse_pos: tuple[int, int]) -> None:
        self._bob_t += delta
        if self.level_select.visible:
            self.level_select.update(mouse_pos)
            return
        if self._controls_open:
            self.ctrl_close_btn.update_hover(mouse_pos)
            return
        if self._settings_open:
            for btn in (self.set_close_btn, self.set_sound_btn, self.set_shake_btn, self.reset_btn):
                btn.update_hover(mouse_pos)
            return
        for btn in (
            self.mute_btn,
            self.continue_btn,
            self.play_btn,
            self.stages_btn,
            self.story_btn,
            self.controls_btn,
            self.settings_btn,
        ):
            btn.update_hover(mouse_pos)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        bg = assets.get_scaled("backgrounds/arena_bg.png", VIEWPORT_W, VIEWPORT_H)
        surface.blit(bg, (0, 0))
        _draw_dim_backdrop(surface, 115)

        f_mono = assets.get_font("mono", 14)
        f_btn = assets.get_font("display", 14)

        # Top-left gear badge
        total_gears = self.game_state.get_total_banked_gears()
        g_badge = pygame.Rect(20, 18, 152, 36)
        draw_glass_panel(surface, g_badge, (20, 25, 36, 235), (214, 173, 76, 184), radius=8)
        surface.blit(assets.get_scaled("sprites/golden_gear.png", 18, 18), (g_badge.x + 12, g_badge.y + 9))
        surface.blit(
            f_mono.render(f"{total_gears} / {TOTAL_GEARS} Gears", True, GOLD_ACCENT),
            (g_badge.x + 36, g_badge.y + 9),
        )
        self.mute_btn.render(surface, f_btn)

        # Main card
        draw_glass_panel(surface, self.card_rect, PANEL_BG, PANEL_BORDER, radius=10)

        # Art row
        art_y = self.card_rect.y + 82
        cx = self.card_rect.centerx
        items = [
            ("sprites/explorer.png", 44, 86, cx - 208, 0.0),
            ("sprites/agent_spike.png", 78, 56, cx - 104, math.sin(self._bob_t * 2.8) * 5.0),
            ("sprites/vault_crest.png", 92, 92, cx, math.sin(self._bob_t * 1.8) * 3.0),
            ("sprites/agent_wall.png", 78, 50, cx + 104, math.sin(self._bob_t * 2.4 + 1.2) * 5.0),
            ("sprites/agent_hole.png", 78, 48, cx + 208, math.sin(self._bob_t * 3.1 + 2.4) * 5.0),
        ]
        for path, w, h, ax, dy in items:
            sp = assets.get_scaled(path, w, h)
            surface.blit(sp, sp.get_rect(center=(ax, int(round(art_y + dy)))))

        # Title & tagline (clean phrase without middots)
        f_title = assets.get_font("display", 46)
        f_sub = assets.get_font("body", 15)
        draw_outlined_text(
            surface,
            "TRUST-ISSUES",
            f_title,
            GOLD_ACCENT,
            (13, 18, 25),
            (cx, self.card_rect.y + 178),
            center=True,
            outline_px=3,
        )
        sub_surf = f_sub.render(
            "Outsmart the Adaptive AI Trap Squad across the Shifting Vault", True, (199, 212, 230)
        )
        surface.blit(sub_surf, sub_surf.get_rect(center=(cx, self.card_rect.y + 226)))

        f_cta = assets.get_font("display", 17)
        self.continue_btn.render(surface, f_cta)
        self.play_btn.render(surface, f_cta)
        for btn in (self.stages_btn, self.story_btn, self.controls_btn, self.settings_btn):
            btn.render(surface, f_btn)

        # Record footer
        f_rec = assets.get_font("mono", 13)
        if self.game_state.best_deaths >= 0:
            best_t = self.game_state.format_time(self.game_state.best_time)
            rec_txt = (
                f"Clears: {self.game_state.total_clears}   |   "
                f"Best Run: {self.game_state.best_deaths} Deaths ({best_t})"
                f"   |   Gears: {total_gears}/{TOTAL_GEARS}"
            )
        else:
            rec_txt = (
                f"Golden Gears: {total_gears} / {TOTAL_GEARS}   |   "
                f"Stages Unlocked: {self.game_state.unlocked_level} / {NUM_LEVELS}"
            )
        rec_surf = f_rec.render(rec_txt, True, EMERALD_ACCENT)
        surface.blit(rec_surf, rec_surf.get_rect(center=(cx, self.card_rect.y + 444)))

        if self._controls_open:
            self._render_controls_modal(surface, assets)
        if self._settings_open:
            self._render_settings_modal(surface, assets)
        self.level_select.render(surface, assets)

    def _render_controls_modal(self, surface: pygame.Surface, assets: AssetManager) -> None:
        _draw_dim_backdrop(surface, 175)
        draw_glass_panel(surface, self.ctrl_rect, PANEL_BG, PANEL_BORDER, radius=10)
        f_hdr = assets.get_font("display", 26)
        f_col = assets.get_font("display", 19)
        f_body = assets.get_font("body", 14)

        draw_outlined_text(
            surface,
            "CONTROLS & TACTICS",
            f_hdr,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.ctrl_rect.x + 24, self.ctrl_rect.y + 18),
        )
        self.ctrl_close_btn.render(surface, assets.get_font("display", 14))

        left_box = pygame.Rect(self.ctrl_rect.x + 24, self.ctrl_rect.y + 78, 344, 354)
        right_box = pygame.Rect(self.ctrl_rect.x + 392, self.ctrl_rect.y + 78, 344, 354)
        draw_glass_panel(surface, left_box, SUBPANEL_BG, SUBPANEL_BORDER, radius=10, top_accent=False)
        draw_glass_panel(surface, right_box, SUBPANEL_BG, SUBPANEL_BORDER, radius=10, top_accent=False)

        surface.blit(f_col.render("Controls", True, CYAN_ACCENT), (left_box.x + 16, left_box.y + 14))
        controls_lines = [
            "Move:  A / D  or  Left / Right",
            "Jump:  Space / W / Up",
            "Quick Dash:  Shift / K / X",
            "Retry Stage:  R",
            "Pause Menu:  Esc / P",
            "AI Debug View:  F3 / Tab",
            "Autonomous Bot:  B",
        ]
        ly = left_box.y + 52
        for line in controls_lines:
            surface.blit(f_body.render(line, True, TEXT_LIGHT), (left_box.x + 16, ly))
            ly += 34

        surface.blit(f_col.render("Vault Tactics", True, CYAN_ACCENT), (right_box.x + 16, right_box.y + 14))
        tips = [
            "1. Watch tile tints: floors and spikes shimmer briefly before springing.",
            "2. Every ambush is A* verified solvable before it activates.",
            "3. Quick Dash crosses wide gaps and slips past slamming walls.",
            "4. Snag Golden Gears and reach the emerald portal to bank them.",
            "5. Press F3 anytime to inspect Kalman arcs and AI telemetry.",
        ]
        ry = right_box.y + 52
        for tip in tips:
            for wl in wrap_text(tip, f_body, right_box.w - 32):
                surface.blit(f_body.render(wl, True, TEXT_LIGHT), (right_box.x + 16, ry))
                ry += 20
            ry += 10

    def _render_settings_modal(self, surface: pygame.Surface, assets: AssetManager) -> None:
        _draw_dim_backdrop(surface, 175)
        draw_glass_panel(surface, self.set_rect, PANEL_BG, PANEL_BORDER, radius=10)
        f_hdr = assets.get_font("display", 26)
        f_body = assets.get_font("body", 16)
        f_btn = assets.get_font("display", 14)

        draw_outlined_text(
            surface,
            "SETTINGS",
            f_hdr,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.set_rect.x + 24, self.set_rect.y + 18),
        )
        self.set_close_btn.render(surface, f_btn)

        surface.blit(
            f_body.render("Sound & Music", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 98)
        )
        surface.blit(
            f_body.render("Screen Shake", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 154)
        )
        self.set_sound_btn.render(surface, f_btn)
        self.set_shake_btn.render(surface, f_btn)
        self.reset_btn.render(surface, f_btn)


class StoryIntroScreen:
    """4-page skippable Story Prologue introducing the Shifting Vault and Trap Squad."""

    BEATS: list[dict[str, Any]] = [
        {
            "title": "THE SHIFTING VAULT",
            "speaker": "Prologue - Act I",
            "accent": (250, 204, 61),
            "body": (
                "Equipped with a bright yellow trench coat and oversized goggles, our nimble explorer "
                "slips into the legendary Shifting Vault—where 15 lost Golden Gears wait behind "
                "deceptive stonework."
            ),
            "images": ["sprites/explorer.png", "sprites/vault_crest.png", "sprites/golden_gear.png"],
        },
        {
            "title": "THE TRAP SQUAD",
            "speaker": "Spike, Wall & Hole Agents",
            "accent": (242, 92, 79),
            "body": (
                "Guarding the five chambers are three mischievous AI Trap Agents: Spike, Wall, and Hole. "
                "Unlike mindless mechanisms, they watch your every move and coordinate ambushes together."
            ),
            "images": ["sprites/agent_spike.png", "sprites/agent_wall.png", "sprites/agent_hole.png"],
        },
        {
            "title": "FAIR PLAY, DIRTY TRICKS",
            "speaker": "Vault Rulebook",
            "accent": (82, 224, 245),
            "body": (
                "Every ambush is mathematically checked to stay solvable—and tiles tint subtly right "
                "before snapping! Outplay sudden combos with tight jumps and your Quick Dash (Shift / K / X)."
            ),
            "images": ["sprites/spike.png", "sprites/icon_dash.png", "sprites/helper_npc.png"],
        },
        {
            "title": "TIME REWIND",
            "speaker": "Explorer's Chronometer",
            "accent": (107, 230, 184),
            "body": (
                "If a trap catches you, time snaps backward! The Trap Agents get dizzy and scramble "
                "into brand-new spots, so no two attempts ever play quite the same. Good luck!"
            ),
            "images": ["sprites/explorer_bonk.png", "sprites/icon_timer.png", "sprites/portal.png"],
        },
    ]

    def __init__(
        self,
        game_state: GameState,
        audio: AudioManager,
        on_finish: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self.audio = audio
        self.on_finish = on_finish
        self._beat_idx: int = 0
        self._bob_t: float = 0.0

        self.card_rect = pygame.Rect((VIEWPORT_W - 680) // 2, 130, 680, 460)
        self.skip_btn = Button(
            pygame.Rect(self.card_rect.right - 294, self.card_rect.bottom - 58, 126, 38),
            "Skip Intro",
            self._finish,
            style="glass",
            font_size=15,
        )
        self.next_btn = Button(
            pygame.Rect(self.card_rect.right - 154, self.card_rect.bottom - 58, 130, 38),
            "Next",
            self._next,
            style="gold",
            font_size=15,
        )
        self.show_beat(0)

    def show_beat(self, idx: int) -> None:
        self._beat_idx = clampi(idx, 0, len(self.BEATS) - 1)
        if self._beat_idx >= len(self.BEATS) - 1:
            self.next_btn.text = "Return to Menu" if self.game_state.story_return_to_title else "Enter Vault!"
        else:
            self.next_btn.text = "Next"
        self.skip_btn.text = "Back" if self.game_state.story_return_to_title else "Skip Intro"

    def _next(self) -> None:
        self.audio.play_sfx("button")
        if self._beat_idx + 1 < len(self.BEATS):
            self.show_beat(self._beat_idx + 1)
        else:
            self._finish()

    def _finish(self) -> None:
        self.audio.play_sfx("button")
        self.game_state.mark_intro_seen()
        self.on_finish()

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_p):
                self._finish()
                return True
            if event.key in (pygame.K_SPACE, pygame.K_RETURN, pygame.K_w, pygame.K_UP):
                self._next()
                return True
        if self.skip_btn.handle_event(event, mouse_pos):
            return True
        if self.next_btn.handle_event(event, mouse_pos):
            return True
        return False

    def update(self, delta: float, mouse_pos: tuple[int, int]) -> None:
        self._bob_t += delta
        self.skip_btn.update_hover(mouse_pos)
        self.next_btn.update_hover(mouse_pos)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        bg = assets.get_scaled("backgrounds/arena_bg.png", VIEWPORT_W, VIEWPORT_H)
        surface.blit(bg, (0, 0))
        _draw_dim_backdrop(surface, 130)
        draw_glass_panel(surface, self.card_rect, PANEL_BG, PANEL_BORDER, radius=10)

        beat = self.BEATS[self._beat_idx]
        accent: tuple[int, int, int] = beat["accent"]
        cx = self.card_rect.centerx

        f_title = assets.get_font("display", 34)
        f_spk = assets.get_font("display", 18)
        f_body = assets.get_font("body", 17)
        f_prog = assets.get_font("display", 16)
        f_btn = assets.get_font("display", 15)

        draw_outlined_text(
            surface,
            str(beat["title"]),
            f_title,
            accent,
            (25, 28, 38),
            (cx, self.card_rect.y + 42),
            center=True,
            outline_px=3,
        )
        spk_surf = f_spk.render(str(beat["speaker"]), True, (224, 230, 240))
        surface.blit(spk_surf, spk_surf.get_rect(center=(cx, self.card_rect.y + 80)))

        # 3 showcase sprites
        imgs: list[str] = beat["images"]
        xs = [cx - 120, cx, cx + 120]
        for i, path in enumerate(imgs):
            raw = assets.get_image(path)
            rw, rh = raw.get_size()
            scale = min(76.0 / max(1, rw), 76.0 / max(1, rh))
            sp = assets.get_scaled(path, max(8, int(rw * scale)), max(8, int(rh * scale)))
            dy = math.sin(self._bob_t * 2.5 + i * 1.1) * 4.0
            surface.blit(sp, sp.get_rect(center=(xs[i], int(round(self.card_rect.y + 150 + dy)))))

        body_rect = pygame.Rect(self.card_rect.x + 28, self.card_rect.y + 216, self.card_rect.w - 56, 160)
        draw_glass_panel(
            surface, body_rect, (15, 20, 31, 230), (61, 76, 102, 230), radius=8, top_accent=False
        )
        by = body_rect.y + 18
        for line in wrap_text(str(beat["body"]), f_body, body_rect.w - 32):
            surface.blit(f_body.render(line, True, (242, 240, 227)), (body_rect.x + 16, by))
            by += 26

        prog = f"Page {self._beat_idx + 1} / {len(self.BEATS)}"
        surface.blit(
            f_prog.render(prog, True, (191, 199, 217)), (self.card_rect.x + 28, self.card_rect.bottom - 50)
        )
        self.skip_btn.render(surface, f_btn)
        self.next_btn.render(surface, f_btn)


class VictoryScreen:
    """Victory & Epilogue screen shown after clearing Level 5."""

    def __init__(
        self,
        game_state: GameState,
        audio: AudioManager,
        on_play_again: Callable[[], None],
        on_select_level: Callable[[int], None],
        on_main_menu: Callable[[], None],
    ) -> None:
        self.game_state = game_state
        self.audio = audio
        self.on_play_again = on_play_again
        self.on_main_menu = on_main_menu
        self.level_select = LevelSelectModal(game_state, audio, on_select_level)

        self.card_rect = pygame.Rect((VIEWPORT_W - 680) // 2, 110, 680, 500)
        by = self.card_rect.bottom - 66
        self.again_btn = Button(
            pygame.Rect(self.card_rect.x + 48, by, 180, 42),
            "Play Again",
            self._click_again,
            style="gold",
            font_size=16,
        )
        self.levels_btn = Button(
            pygame.Rect(self.card_rect.x + 250, by, 180, 42),
            "Stage Select",
            self._open_levels,
            style="glass",
            font_size=15,
        )
        self.menu_btn = Button(
            pygame.Rect(self.card_rect.x + 452, by, 180, 42),
            "Main Menu",
            self._click_menu,
            style="glass",
            font_size=15,
        )

    def _click_again(self) -> None:
        self.audio.play_sfx("button")
        self.on_play_again()

    def _open_levels(self) -> None:
        self.audio.play_sfx("button")
        self.level_select.open()

    def _click_menu(self) -> None:
        self.audio.play_sfx("button")
        self.on_main_menu()

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if self.level_select.visible:
            return self.level_select.handle_event(event, mouse_pos)
        for btn in (self.again_btn, self.levels_btn, self.menu_btn):
            if btn.handle_event(event, mouse_pos):
                return True
        return False

    def update(self, mouse_pos: tuple[int, int]) -> None:
        if self.level_select.visible:
            self.level_select.update(mouse_pos)
            return
        for btn in (self.again_btn, self.levels_btn, self.menu_btn):
            btn.update_hover(mouse_pos)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        bg = assets.get_scaled("backgrounds/arena_bg.png", VIEWPORT_W, VIEWPORT_H)
        surface.blit(bg, (0, 0))
        _draw_dim_backdrop(surface, 130)
        draw_glass_panel(surface, self.card_rect, PANEL_BG, PANEL_BORDER, radius=10)

        cx = self.card_rect.centerx
        total_gears = self.game_state.get_total_banked_gears()
        rank = "Unflappable Legend"
        if self.game_state.deaths > 20:
            rank = "Stubborn Explorer"
        elif self.game_state.deaths > 10:
            rank = "Trap Dodger"
        elif self.game_state.deaths > 3:
            rank = "Sharp Tactician"
        if total_gears >= TOTAL_GEARS and self.game_state.deaths <= 5:
            rank = "Grand Master of the Vault"

        f_title = assets.get_font("display", 42)
        f_rank = assets.get_font("display", 24)
        f_gear = assets.get_font("display", 20)
        f_body = assets.get_font("body", 16)

        draw_outlined_text(
            surface,
            "VAULT CONQUERED!",
            f_title,
            (250, 204, 56),
            (28, 31, 41),
            (cx, self.card_rect.y + 46),
            center=True,
            outline_px=3,
        )
        r_surf = f_rank.render(f"Rank: {rank}", True, EMERALD_ACCENT)
        surface.blit(r_surf, r_surf.get_rect(center=(cx, self.card_rect.y + 92)))

        t_elapsed = self.game_state.format_time(self.game_state.elapsed_time)
        stats = f"Total Deaths: {self.game_state.deaths}   |   Total Time: {t_elapsed}"
        s_surf = f_body.render(stats, True, TEXT_LIGHT)
        surface.blit(s_surf, s_surf.get_rect(center=(cx, self.card_rect.y + 132)))

        g_surf = f_gear.render(f"Golden Gears Found: {total_gears} / {TOTAL_GEARS}", True, (250, 219, 87))
        surface.blit(g_surf, g_surf.get_rect(center=(cx, self.card_rect.y + 170)))

        if self.game_state.best_deaths >= 0:
            t_best = self.game_state.format_time(self.game_state.best_time)
            best = f"Best Run Record: {self.game_state.best_deaths} Deaths  |  {t_best}"
            b_surf = f_body.render(best, True, TEXT_MUTED)
            surface.blit(b_surf, b_surf.get_rect(center=(cx, self.card_rect.y + 206)))

        ep_rect = pygame.Rect(self.card_rect.x + 36, self.card_rect.y + 236, self.card_rect.w - 72, 162)
        draw_glass_panel(
            surface, ep_rect, (28, 31, 41, 225), (214, 107, 245, 217), radius=12, top_accent=False
        )
        if total_gears >= TOTAL_GEARS:
            ep_txt = (
                "Epilogue: All 15 Golden Gears secured! Even inverted gravity couldn't stop our "
                "yellow-coated explorer—leaving Spike, Wall, and Hole Agents arguing over who "
                "forgot to lock the ceiling!"
            )
        else:
            ep_txt = (
                "Epilogue: Out through the Vault Core portal! Spike blames Wall, Wall blames Hole, "
                "and Hole insists the floor WAS there a second ago. "
                f"({total_gears}/15 Gears found—replay stages to collect them all!)"
            )
        ey = ep_rect.y + 20
        for line in wrap_text(ep_txt, f_body, ep_rect.w - 36):
            surface.blit(f_body.render(line, True, TEXT_LIGHT), (ep_rect.x + 18, ey))
            ey += 25

        self.again_btn.render(surface, assets.get_font("display", 16))
        self.levels_btn.render(surface, assets.get_font("display", 15))
        self.menu_btn.render(surface, assets.get_font("display", 15))
        self.level_select.render(surface, assets)
