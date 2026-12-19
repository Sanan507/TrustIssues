"""Full UI screens & modals: TitleScreen, StoryIntroScreen, LevelSelectModal, PauseOverlay, VictoryScreen."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Any, Callable

import pygame

from ..config import (
    CYAN_ACCENT,
    EMERALD_ACCENT,
    GEARS_PER_LEVEL,
    GOLD_ACCENT,
    LEVEL_GEAR_THRESHOLDS,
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
from ..game_state import KEY_ACTION_LABELS, format_key_name
from ..math_utils import clampi
from .widgets import Button, draw_glass_panel, draw_hero_title, draw_outlined_text, wrap_text

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..audio import AudioManager
    from ..game_state import GameState


def _draw_reset_icon(surface, rect, color):
    #draw clockwise circular reset arrow inside button
    cx, cy = rect.center
    r = 6
    pts = []
    for deg in range(50, 326, 15):
        rad = math.radians(deg)
        pts.append((cx + r * math.cos(rad), cy + r * math.sin(rad)))
    pygame.draw.lines(surface, color, False, pts, 2)
    #arrowhead at tip pointing along clockwise tangent
    tip_x, tip_y = pts[-1]
    pygame.draw.polygon(
        surface,
        color,
        [(tip_x + 2, tip_y + 2), (tip_x + 2, tip_y - 4), (tip_x - 4, tip_y + 1)],
    )


def _draw_dim_backdrop(surface: pygame.Surface, alpha: int = 165) -> None:
    dim = pygame.Surface((VIEWPORT_W, VIEWPORT_H), pygame.SRCALPHA)
    dim.fill((8, 10, 16, alpha))
    surface.blit(dim, (0, 0))


def _draw_rating_gear(surface, assets, center, tier, earned, size=22):
    tier_colors = {
        "bronze": (202, 131, 73),
        "silver": (184, 197, 212),
        "gold": (255, 221, 92),
    }
    color = tier_colors[tier] if earned else (75, 81, 94)
    raw_gear = assets.get_image("sprites/golden_gear.png")
    gear_mask = pygame.mask.from_surface(raw_gear)
    gear = gear_mask.to_surface(setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))
    gear = pygame.transform.smoothscale(gear, (size, size))
    surface.blit(gear, gear.get_rect(center=center))
    hub_radius = max(2, int(size * 0.22))
    hub_color = (229, 232, 224) if earned else (94, 98, 108)
    pygame.draw.circle(surface, hub_color, center, hub_radius)
    if size >= 28:
        if earned:
            shine = (255, 246, 185)
            pygame.draw.line(
                surface,
                shine,
                (center[0] + 17, center[1] - 20),
                (center[0] + 17, center[1] - 12),
                2,
            )
            pygame.draw.line(
                surface,
                shine,
                (center[0] + 13, center[1] - 16),
                (center[0] + 21, center[1] - 16),
                2,
            )


def _draw_rating_gears(surface, assets, center, count, size=22):
    count = max(0, min(3, count))
    if count == 0:
        return
    tier = ("bronze", "silver", "gold")[count - 1]
    spacing = int(size * 1.08)
    start_x = center[0] - (count - 1) * spacing // 2
    for i in range(count):
        _draw_rating_gear(
            surface,
            assets,
            (start_x + i * spacing, center[1]),
            tier,
            True,
            size=size,
        )


def _result_progress(elapsed):
    return min(1.0, elapsed / 1.4)


def _count_down_result(value, progress, extra):
    return int(math.ceil(value + extra * (1.0 - progress)))


def _count_up_result(value, progress):
    return int(value * progress)


class LevelSelectModal:
    """Reusable Stage Select overlay showing all 6 stages and saved records."""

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
            text="Back",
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
            "STAGES",
            f_hdr,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.card_rect.x + 24, self.card_rect.y + 18),
        )

        gt = f"{self.game_state.get_total_earned_stars()} / {NUM_LEVELS * 3} Stars"
        gt_surf = f_mono.render(gt, True, GOLD_ACCENT)
        badge_w = max(164, 62 + gt_surf.get_width() + 14)
        gear_badge = pygame.Rect(self.close_btn.rect.x - 12 - badge_w, self.card_rect.y + 18, badge_w, 34)
        draw_glass_panel(surface, gear_badge, (20, 25, 36, 235), (214, 173, 76, 185), radius=8)
        raw_badge_gear = assets.get_image("sprites/golden_gear.png")
        badge_gear = pygame.mask.from_surface(raw_badge_gear).to_surface(
            setcolor=(255, 213, 69, 255), unsetcolor=(0, 0, 0, 0)
        )
        badge_gear = pygame.transform.smoothscale(badge_gear, (13, 13))
        for i in range(3):
            surface.blit(badge_gear, (gear_badge.x + 8 + i * 14, gear_badge.y + 10))
        surface.blit(gt_surf, gt_surf.get_rect(midleft=(gear_badge.x + 56, gear_badge.centery)))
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
            cx = self.card_rect.x + 32 + col * (card_w + 22)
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

            # Thin stage-theme accent strip along top edge previewing each chamber's mood
            theme_colors = {
                1: (224, 174, 86),
                2: (71, 204, 173),
                3: (118, 152, 208),
                4: (232, 134, 68),
                5: (192, 118, 240),
                6: (88, 202, 156),
            }
            tc = theme_colors.get(lvl, (214, 173, 76))
            if not is_unlocked:
                tc = (76, 84, 102)
            pygame.draw.rect(
                surface,
                tc,
                pygame.Rect(crect.x + 12, crect.y + 1, crect.w - 24, 3),
                border_radius=2,
            )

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
            rating_gears = set(st.get("ratingGears", []))
            _draw_rating_gears(
                surface,
                assets,
                (crect.right - 42, crect.y + 44),
                len(rating_gears),
                size=16,
            )
            surface.blit(
                f_body.render(str(info.get("subtitle", "")), True, TEXT_MUTED), (crect.x + 14, crect.y + 58)
            )

            t_str = self.game_state.format_time(best_t) if best_t >= 0.0 else "--:--"
            d_str = str(best_d) if best_d >= 0 else "--"
            stats = [
                (ic_timer, f"Best Time: {t_str}"),
                (ic_skull, f"Deaths: {d_str}"),
                (ic_gear, f"Gears: {gears_cnt} / {GEARS_PER_LEVEL}"),
            ]
            sy = crect.y + 84
            for icon, txt in stats:
                surface.blit(icon, (crect.x + 14, sy + 1))
                surface.blit(f_body.render(txt, True, (224, 222, 209)), (crect.x + 36, sy))
                sy += 21

            btn.render(surface, f_btn)


class SettingsModal:
    #shared settings, controls, and tactics modal for main menu and pause menu

    def __init__(
        self,
        game_state,
        audio,
        allow_reset=True,
        on_toggle_fullscreen=None,
        get_fullscreen=None,
    ):
        self.game_state = game_state
        self.audio = audio
        self.allow_reset = allow_reset
        self._on_toggle_fullscreen = on_toggle_fullscreen
        self._get_fullscreen = get_fullscreen
        self._reset_armed = False
        self._ai_reset_status = ""
        self._controls_open = False
        self._tactics_open = False
        self._settings_open = False
        self._listening_action = None
        self._key_warning = ""
        self._key_warning_timer = 0.0

        #controls modal buttons
        self.ctrl_rect = pygame.Rect((VIEWPORT_W - 500) // 2, 105, 500, 510)
        self.ctrl_close_btn = Button(
            pygame.Rect(self.ctrl_rect.right - 102, self.ctrl_rect.y + 18, 82, 34),
            "Back",
            self._close_controls,
            style="glass",
            font_size=14,
        )
        self._key_buttons = {}
        self._key_reset_buttons = {}
        key_y = self.ctrl_rect.y + 122
        for action, _label in KEY_ACTION_LABELS:
            self._key_buttons[action] = Button(
                pygame.Rect(self.ctrl_rect.right - 196, key_y, 124, 28),
                "",
                lambda act=action: self._start_rebind(act),
                style="glass",
                font_size=13,
            )
            self._key_reset_buttons[action] = Button(
                pygame.Rect(self.ctrl_rect.right - 64, key_y, 28, 28),
                "",
                lambda act=action: self._reset_single_key(act),
                style="glass",
                font_size=13,
            )
            key_y += 35
        self.ctrl_reset_btn = Button(
            pygame.Rect(self.ctrl_rect.x + 36, self.ctrl_rect.bottom - 58, self.ctrl_rect.w - 72, 34),
            "Reset Default Keys",
            self._reset_key_bindings,
            style="glass",
            font_size=13,
        )

        #tactics modal buttons
        self.tact_rect = pygame.Rect((VIEWPORT_W - 520) // 2, 160, 520, 380)
        self.tact_back_btn = Button(
            pygame.Rect(self.tact_rect.right - 102, self.tact_rect.y + 18, 82, 34),
            "Back",
            self._close_tactics,
            style="glass",
            font_size=14,
        )

        #settings modal buttons
        set_h = 516 if self.allow_reset else 448
        set_y = (VIEWPORT_H - set_h) // 2
        self.set_rect = pygame.Rect((VIEWPORT_W - 480) // 2, set_y, 480, set_h)
        self.set_close_btn = Button(
            pygame.Rect(self.set_rect.right - 102, self.set_rect.y + 18, 82, 34),
            "Close",
            self.close,
            style="glass",
            font_size=14,
        )
        self.set_fullscreen_btn = Button(
            pygame.Rect(self.set_rect.right - 158, self.set_rect.y + 162, 130, 34),
            "Windowed",
            self._toggle_fullscreen,
            style="glass",
            font_size=13,
        )
        self.set_shake_btn = Button(
            pygame.Rect(self.set_rect.right - 138, self.set_rect.y + 210, 110, 34),
            "On",
            self._toggle_shake,
            style="glass",
            font_size=14,
        )
        self.set_controls_btn = Button(
            pygame.Rect(self.set_rect.right - 138, self.set_rect.y + 258, 110, 34),
            "Configure",
            self._open_controls,
            style="glass",
            font_size=14,
        )
        self.set_tactics_btn = Button(
            pygame.Rect(self.set_rect.right - 138, self.set_rect.y + 306, 110, 34),
            "View",
            self._open_tactics,
            style="glass",
            font_size=14,
        )
        self.reset_ai_btn = Button(
            pygame.Rect(self.set_rect.right - 188, self.set_rect.y + 354, 160, 34),
            "Reset AI Memory",
            self._click_reset_ai,
            style="glass",
            accent=(71, 219, 250, 215),
            font_size=13,
        )
        self.reset_btn = Button(
            pygame.Rect(self.set_rect.x + 28, self.set_rect.y + 444, self.set_rect.w - 56, 40),
            "Reset Saved Progress",
            self._click_reset,
            style="glass",
            accent=(219, 87, 87, 217),
            font_size=14,
            visible=self.allow_reset,
        )
        self.refresh()
        control_w = 198
        control_gap = 12
        control_y = self.set_rect.y + 112
        control_x = self.set_rect.x + 28
        self.sound_icon_rect = pygame.Rect(control_x, control_y, 30, 30)
        self.sound_bar_rect = pygame.Rect(control_x + 40, control_y + 13, 158, 5)
        self.music_icon_rect = pygame.Rect(control_x + control_w + control_gap, control_y, 30, 30)
        self.music_bar_rect = pygame.Rect(control_x + control_w + control_gap + 40, control_y + 13, 158, 5)
        self._dragging_volume = None

    @property
    def is_open(self):
        return self._settings_open or self._controls_open or self._tactics_open

    def open(self):
        self.audio.play_sfx("button")
        self._reset_armed = False
        self._ai_reset_status = ""
        self.refresh()
        self._settings_open = True

    def close(self):
        self.audio.play_sfx("button")
        self._reset_armed = False
        self._ai_reset_status = ""
        self._listening_action = None
        self._key_warning = ""
        self._key_warning_timer = 0.0
        self._settings_open = False
        self._controls_open = False
        self._tactics_open = False

    def _toggle_fullscreen(self):
        self.audio.play_sfx("button")
        if self._on_toggle_fullscreen is not None:
            self._on_toggle_fullscreen()
        self.refresh()

    def refresh(self):
        is_fs = bool(self._get_fullscreen()) if self._get_fullscreen is not None else False
        self.set_fullscreen_btn.text = "Fullscreen" if is_fs else "Windowed"
        self.set_shake_btn.text = "On" if self.game_state.screen_shake_enabled else "Off"
        self.reset_btn.text = "Click Again to Confirm Reset" if self._reset_armed else "Reset Saved Progress"
        for action, btn in self._key_buttons.items():
            if self._listening_action == action:
                btn.text = "Press a key..."
                btn.accent = (224, 184, 76, 255)
            else:
                btn.text = format_key_name(self.game_state.key_bindings[action])
                btn.accent = (102, 118, 145, 200)

    def _open_controls(self):
        self.audio.play_sfx("button")
        self._settings_open = False
        self._listening_action = None
        self._key_warning = ""
        self._key_warning_timer = 0.0
        self.refresh()
        self._controls_open = True

    def _close_controls(self):
        self.audio.play_sfx("button")
        self._listening_action = None
        self._key_warning = ""
        self._key_warning_timer = 0.0
        self._controls_open = False
        self._settings_open = True

    def _open_tactics(self):
        self.audio.play_sfx("button")
        self._settings_open = False
        self._tactics_open = True

    def _close_tactics(self):
        self.audio.play_sfx("button")
        self._tactics_open = False
        self._settings_open = True

    def _start_rebind(self, action):
        self.audio.play_sfx("button")
        self._key_warning = ""
        self._key_warning_timer = 0.0
        self._listening_action = None if self._listening_action == action else action
        self.refresh()

    def _show_conflict_warning(self, key_code, conflict_action):
        label_map = dict(KEY_ACTION_LABELS)
        other_label = label_map.get(conflict_action, conflict_action)
        key_lbl = format_key_name(key_code)
        self._key_warning = f"'{key_lbl}' is already assigned to {other_label}."
        self._key_warning_timer = 3.5

    def _reset_single_key(self, action):
        self.audio.play_sfx("button")
        self._listening_action = None
        conflict = self.game_state.reset_single_key_binding(action)
        if conflict is not None:
            from ..game_state import DEFAULT_KEY_BINDINGS

            self._show_conflict_warning(DEFAULT_KEY_BINDINGS[action], conflict)
        else:
            self._key_warning = ""
            self._key_warning_timer = 0.0
        self.refresh()

    def _reset_key_bindings(self):
        self.audio.play_sfx("button")
        self._listening_action = None
        self._key_warning = ""
        self._key_warning_timer = 0.0
        self.game_state.reset_key_bindings()
        self.refresh()

    def _toggle_game_sound(self):
        self.game_state.set_game_sound_enabled(not self.game_state.game_sound_enabled)
        self.audio.play_sfx("button")

    def _toggle_music(self):
        self.game_state.set_music_enabled(not self.game_state.music_enabled)
        self.audio.play_sfx("button")

    def _set_volume_from_mouse(self, control, mouse_x, preview=False):
        bar = self.sound_bar_rect if control == "sound" else self.music_bar_rect
        volume = max(0.0, min(1.0, (mouse_x - bar.x) / bar.w))
        if control == "sound":
            self.game_state.set_game_sound_volume(volume)
            if preview and self.game_state.game_sound_enabled:
                self.audio.play_sfx("button")
        else:
            self.game_state.set_music_volume(volume)

    def _toggle_shake(self):
        self.audio.play_sfx("button")
        self.game_state.set_screen_shake_enabled(not self.game_state.screen_shake_enabled)
        self.refresh()

    def _click_reset_ai(self):
        self.audio.play_sfx("button")
        reset_fn = getattr(self.game_state, "reset_ai_memory", lambda: None)
        reset_fn()
        self._ai_reset_status = "AI memory cleared — traps will re-learn from scratch."
        self.refresh()

    def _click_reset(self):
        self.audio.play_sfx("button")
        if not self._reset_armed:
            self._reset_armed = True
            self.refresh()
            return
        self._reset_armed = False
        self.game_state.reset_all_progress()
        self.refresh()

    def handle_event(self, event, mouse_pos):
        if not self.is_open:
            return False
        if self._controls_open and self._listening_action is not None:
            if event.type == pygame.KEYDOWN:
                conflict = self.game_state.set_key_binding(self._listening_action, event.key)
                if conflict is not None:
                    self._show_conflict_warning(event.key, conflict)
                else:
                    self._key_warning = ""
                    self._key_warning_timer = 0.0
                self._listening_action = None
                self.audio.play_sfx("button")
                self.refresh()
                return True
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
                self._listening_action = None
                self.refresh()
                return True

        if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_p):
            if self._controls_open:
                self._close_controls()
                return True
            if self._tactics_open:
                self._close_tactics()
                return True
            if self._settings_open:
                self.close()
                return True

        if self._settings_open:
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.sound_icon_rect.collidepoint(mouse_pos):
                    self._toggle_game_sound()
                    return True
                if self.music_icon_rect.collidepoint(mouse_pos):
                    self._toggle_music()
                    return True
                if self.sound_bar_rect.inflate(0, 20).collidepoint(mouse_pos):
                    self._dragging_volume = "sound"
                    self._set_volume_from_mouse("sound", mouse_pos[0], preview=True)
                    return True
                if self.music_bar_rect.inflate(0, 20).collidepoint(mouse_pos):
                    self._dragging_volume = "music"
                    self._set_volume_from_mouse("music", mouse_pos[0])
                    return True
            if event.type == pygame.MOUSEMOTION and self._dragging_volume is not None:
                self._set_volume_from_mouse(self._dragging_volume, mouse_pos[0])
                return True
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                if self._dragging_volume is not None:
                    self._set_volume_from_mouse(self._dragging_volume, mouse_pos[0])
                    self._dragging_volume = None
                    return True

        if self._controls_open:
            if self.ctrl_close_btn.handle_event(event, mouse_pos):
                return True
            if self.ctrl_reset_btn.handle_event(event, mouse_pos):
                return True
            for btn in self._key_buttons.values():
                if btn.handle_event(event, mouse_pos):
                    return True
            for btn in self._key_reset_buttons.values():
                if btn.handle_event(event, mouse_pos):
                    return True
            return True
        if self._tactics_open:
            self.tact_back_btn.handle_event(event, mouse_pos)
            return True
        if self._settings_open:
            for btn in (
                self.set_close_btn,
                self.set_fullscreen_btn,
                self.set_shake_btn,
                self.set_controls_btn,
                self.set_tactics_btn,
                self.reset_ai_btn,
                self.reset_btn,
            ):
                if btn.handle_event(event, mouse_pos):
                    return True
            return True
        return False

    def update(self, delta, mouse_pos):
        if self._key_warning_timer > 0.0:
            self._key_warning_timer = max(0.0, self._key_warning_timer - delta)
            if self._key_warning_timer <= 0.0:
                self._key_warning = ""
        if self._controls_open:
            self.ctrl_close_btn.update_hover(mouse_pos)
            self.ctrl_reset_btn.update_hover(mouse_pos)
            for btn in self._key_buttons.values():
                btn.update_hover(mouse_pos)
            for btn in self._key_reset_buttons.values():
                btn.update_hover(mouse_pos)
        elif self._tactics_open:
            self.tact_back_btn.update_hover(mouse_pos)
        elif self._settings_open:
            for btn in (
                self.set_close_btn,
                self.set_fullscreen_btn,
                self.set_shake_btn,
                self.set_controls_btn,
                self.set_tactics_btn,
                self.reset_ai_btn,
                self.reset_btn,
            ):
                btn.update_hover(mouse_pos)

    def render(self, surface, assets):
        if self._controls_open:
            self._render_controls_modal(surface, assets)
        if self._tactics_open:
            self._render_tactics_modal(surface, assets)
        if self._settings_open:
            self._render_settings_modal(surface, assets)

    def _render_controls_modal(self, surface, assets):
        _draw_dim_backdrop(surface, 175)
        draw_glass_panel(surface, self.ctrl_rect, PANEL_BG, PANEL_BORDER, radius=10)
        f_hdr = assets.get_font("display", 26)
        f_col = assets.get_font("display", 18)
        f_body = assets.get_font("body", 14)

        draw_outlined_text(
            surface,
            "CONTROLS",
            f_hdr,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.ctrl_rect.x + 24, self.ctrl_rect.y + 18),
        )
        self.ctrl_close_btn.render(surface, assets.get_font("display", 14))

        box = pygame.Rect(self.ctrl_rect.x + 24, self.ctrl_rect.y + 74, self.ctrl_rect.w - 48, 362)
        draw_glass_panel(surface, box, SUBPANEL_BG, SUBPANEL_BORDER, radius=10, top_accent=False)

        surface.blit(f_col.render("Key Bindings", True, CYAN_ACCENT), (box.x + 16, box.y + 14))
        f_key = assets.get_font("display", 13)
        ly = box.y + 48
        for action, label in KEY_ACTION_LABELS:
            lbl_surf = f_body.render(label, True, TEXT_LIGHT)
            surface.blit(lbl_surf, (box.x + 16, ly + 4))
            self._key_buttons[action].render(surface, f_key)
            rbtn = self._key_reset_buttons[action]
            rbtn.render(surface, f_key)
            r_col = (255, 255, 255) if rbtn.hovered else (188, 198, 214)
            _draw_reset_icon(surface, rbtn.rect, r_col)
            ly += 35

        if self._key_warning:
            f_warn = assets.get_font("body", 13)
            w_surf = f_warn.render(self._key_warning, True, (245, 118, 118))
            surface.blit(w_surf, w_surf.get_rect(center=(self.ctrl_rect.centerx, box.bottom - 16)))

        self.ctrl_reset_btn.render(surface, f_key)

    def _render_tactics_modal(self, surface, assets):
        _draw_dim_backdrop(surface, 175)
        draw_glass_panel(surface, self.tact_rect, PANEL_BG, PANEL_BORDER, radius=10)
        f_hdr = assets.get_font("display", 26)
        f_body = assets.get_font("body", 14)

        draw_outlined_text(
            surface,
            "VAULT TACTICS",
            f_hdr,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.tact_rect.x + 24, self.tact_rect.y + 18),
        )
        self.tact_back_btn.render(surface, assets.get_font("display", 14))

        box = pygame.Rect(self.tact_rect.x + 24, self.tact_rect.y + 76, self.tact_rect.w - 48, 278)
        draw_glass_panel(surface, box, SUBPANEL_BG, SUBPANEL_BORDER, radius=10, top_accent=False)

        tips = [
            "1. Watch tile tints: floors and spikes shimmer briefly before springing.",
            "2. Every ambush is A* verified solvable before it activates.",
            "3. Quick Dash crosses wide gaps and slips past slamming walls.",
            "4. Snag Golden Gears and reach the emerald portal to bank them.",
            "5. Press AI Debug anytime to inspect Kalman arcs and AI telemetry.",
        ]
        ry = box.y + 22
        for tip in tips:
            for wl in wrap_text(tip, f_body, box.w - 32):
                surface.blit(f_body.render(wl, True, TEXT_LIGHT), (box.x + 16, ry))
                ry += 20
            ry += 12

    def _render_settings_modal(self, surface, assets):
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
            f_body.render("Game Sound", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 86)
        )
        surface.blit(
            f_body.render("Music", True, TEXT_LIGHT), (self.set_rect.x + 28 + 210, self.set_rect.y + 86)
        )
        surface.blit(
            f_body.render("Display Mode", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 168)
        )
        surface.blit(
            f_body.render("Screen Shake", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 216)
        )
        surface.blit(
            f_body.render("Controls", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 264)
        )
        surface.blit(
            f_body.render("Vault Tactics", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 312)
        )
        surface.blit(
            f_body.render("AI Memory", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 360)
        )
        self._render_audio_control(
            surface,
            self.sound_icon_rect,
            self.sound_bar_rect,
            self.game_state.game_sound_volume,
            self.game_state.game_sound_enabled,
        )
        self._render_audio_control(
            surface,
            self.music_icon_rect,
            self.music_bar_rect,
            self.game_state.music_volume,
            self.game_state.music_enabled,
        )
        self.set_fullscreen_btn.render(surface, assets.get_font("display", 13))
        self.set_shake_btn.render(surface, f_btn)
        self.set_controls_btn.render(surface, f_btn)
        self.set_tactics_btn.render(surface, f_btn)
        self.reset_ai_btn.render(surface, assets.get_font("display", 13))
        if self._ai_reset_status:
            f_status = assets.get_font("body", 12)
            st_surf = f_status.render(self._ai_reset_status, True, EMERALD_ACCENT)
            surface.blit(st_surf, (self.set_rect.x + 28, self.set_rect.y + 398))
        self.reset_btn.render(surface, f_btn)

    def _render_audio_control(self, surface, icon_rect, bar_rect, volume, enabled):
        color = (242, 190, 61) if enabled else (166, 170, 179)
        pygame.draw.polygon(
            surface,
            color,
            [
                (icon_rect.x + 5, icon_rect.y + 11),
                (icon_rect.x + 11, icon_rect.y + 11),
                (icon_rect.x + 20, icon_rect.y + 5),
                (icon_rect.x + 20, icon_rect.y + 25),
                (icon_rect.x + 11, icon_rect.y + 19),
                (icon_rect.x + 5, icon_rect.y + 19),
            ],
        )
        if enabled:
            pygame.draw.arc(
                surface,
                color,
                pygame.Rect(icon_rect.x + 15, icon_rect.y + 7, 13, 16),
                -1.0,
                1.0,
                2,
            )
        else:
            pygame.draw.line(
                surface,
                (240, 105, 92),
                (icon_rect.x + 4, icon_rect.y + 4),
                (icon_rect.x + 27, icon_rect.y + 27),
                2,
            )
        track_color = (76, 82, 95) if not enabled else (116, 126, 145)
        pygame.draw.rect(surface, track_color, bar_rect, border_radius=3)
        fill_rect = pygame.Rect(bar_rect.x, bar_rect.y, int(bar_rect.w * volume), bar_rect.h)
        if fill_rect.w > 0:
            fill_color = (116, 116, 120) if not enabled else color
            pygame.draw.rect(surface, fill_color, fill_rect, border_radius=3)
        knob_x = bar_rect.x + int(bar_rect.w * volume)
        pygame.draw.circle(surface, (116, 116, 120) if not enabled else color, (knob_x, bar_rect.centery), 6)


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
        on_toggle_fullscreen: Callable[[], None] | None = None,
        get_fullscreen: Callable[[], bool] | None = None,
    ) -> None:
        self.game_state = game_state
        self.audio = audio
        self.visible: bool = False
        self.settings_modal = SettingsModal(
            game_state,
            audio,
            allow_reset=False,
            on_toggle_fullscreen=on_toggle_fullscreen,
            get_fullscreen=get_fullscreen,
        )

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
        self.settings_btn = Button(
            pygame.Rect(cx, self.card_rect.y + 228, cw, 38),
            "Settings",
            self._open_settings,
            style="glass",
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
            self.settings_btn,
            self.ai_btn,
            self.bot_btn,
            self.menu_btn,
        ]

    def open(self) -> None:
        self.visible = True
        self._refresh_labels()
        self.audio.play_sfx("button", 0.04, -2.0)

    def close(self) -> None:
        self.visible = False
        self.settings_modal.close()
        self.audio.play_sfx("button", 0.04, -2.0)

    def _open_settings(self) -> None:
        self.settings_modal.open()

    def _toggle_ai(self) -> None:
        self.audio.play_sfx("button")
        self.game_state.set_ai_debug_enabled(not self.game_state.ai_debug_enabled)
        self._refresh_labels()

    def _toggle_bot(self) -> None:
        self.audio.play_sfx("button")
        self.game_state.set_bot_player_enabled(not self.game_state.bot_player_enabled)
        self._refresh_labels()

    def _refresh_labels(self) -> None:
        self.ai_btn.text = "AI View: On" if self.game_state.ai_debug_enabled else "AI View: Off"
        self.bot_btn.text = "Bot Player: On" if self.game_state.bot_player_enabled else "Bot Player: Off"
        self.ai_btn.accent = (71, 219, 250, 242) if self.game_state.ai_debug_enabled else (82, 102, 138, 224)
        self.bot_btn.accent = (
            (87, 235, 173, 242) if self.game_state.bot_player_enabled else (82, 102, 138, 224)
        )

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.visible:
            return False
        if self.settings_modal.is_open:
            return self.settings_modal.handle_event(event, mouse_pos)
        for btn in self._buttons:
            if btn.handle_event(event, mouse_pos):
                return True
        return True

    def update(self, mouse_pos: tuple[int, int], delta: float = 0.0) -> None:
        if not self.visible:
            return
        if self.settings_modal.is_open:
            self.settings_modal.update(delta, mouse_pos)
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
        s1 = f"Stage {self.game_state.current_level}: {info.get('name', '')}"
        t1 = assets.get_font("body", 15).render(s1, True, (199, 209, 224))
        surface.blit(t1, t1.get_rect(center=(self.card_rect.centerx, self.card_rect.y + 72)))

        for btn in self._buttons:
            btn.render(surface, f_btn)

        self.settings_modal.render(surface, assets)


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
        on_exit: Callable[[], None] | None = None,
        on_toggle_fullscreen: Callable[[], None] | None = None,
        get_fullscreen: Callable[[], bool] | None = None,
    ) -> None:
        self.game_state = game_state
        self.audio = audio
        self.on_play_new = on_play_new
        self.on_continue = on_continue
        self.on_story = on_story
        self.on_exit = on_exit
        self._on_toggle_fullscreen = on_toggle_fullscreen
        self._get_fullscreen = get_fullscreen

        self._bob_t: float = 0.0
        rng = random.Random()
        self._menu_effects = []
        top_slots = [
            (rng.randint(40, 72), rng.randint(82, 112)),
            (rng.randint(350, 385), rng.randint(68, 100)),
            (rng.randint(710, 745), rng.randint(84, 116)),
            (rng.randint(1050, 1085), rng.randint(70, 102)),
        ]
        for x, y in top_slots:
            self._menu_effects.append(
                {
                    "kind": rng.choice(("ledge", "platform")),
                    "x": x,
                    "y": y,
                    "count": rng.randint(2, 4),
                    "direction": rng.choice((-1, 1)),
                    "phase": rng.uniform(0.0, 7.0),
                    "period": rng.uniform(3.5, 6.0),
                    "duty": rng.uniform(0.78, 0.9),
                }
            )

        side_effects = [
            ("platform", 32, 238, 4),
            ("wall", 226, 300, 3),
            ("spike_platform", 70, 410, 4),
            ("stairs", 32, 592, 4),
            ("gear", 242, 238, 1),
            ("gear", 246, 500, 1),
            ("platform", 1110, 252, 4),
            ("wall", 1004, 300, 3),
            ("spike_platform", 1038, 422, 4),
            ("stairs", 1224, 592, 4),
            ("gear", 1200, 350, 1),
            ("gear", 1008, 500, 1),
        ]
        for kind, x, y, count in side_effects:
            self._menu_effects.append(
                {
                    "kind": kind,
                    "x": x,
                    "y": y,
                    "count": count,
                    "direction": -1 if x > VIEWPORT_W // 2 else 1,
                    "phase": rng.uniform(0.0, 8.0),
                    "period": rng.uniform(5.5, 9.0),
                    "duty": rng.uniform(0.62, 0.76),
                }
            )

        self._menu_gaps = [
            {
                "x": rng.randint(3, 8) * 40,
                "width": rng.randint(2, 3) * 40,
                "phase": rng.uniform(0.0, 8.0),
                "period": rng.uniform(5.0, 8.0),
            },
            {
                "x": rng.randint(20, 25) * 40,
                "width": rng.randint(2, 3) * 40,
                "phase": rng.uniform(0.0, 8.0),
                "period": rng.uniform(5.0, 8.0),
            },
        ]

        self.level_select = LevelSelectModal(game_state, audio, on_select_level)
        self.settings_modal = SettingsModal(
            game_state,
            audio,
            allow_reset=False,
            on_toggle_fullscreen=on_toggle_fullscreen,
            get_fullscreen=get_fullscreen,
        )

        self.card_rect = pygame.Rect((VIEWPORT_W - 690) // 2, 136, 690, 446)
        self.settings_btn = Button(
            pygame.Rect(VIEWPORT_W - 58, 18, 38, 38),
            "",
            self._open_settings,
            style="glass",
            font_size=14,
        )
        self.fullscreen_btn = Button(
            pygame.Rect(VIEWPORT_W - 104, 18, 38, 38),
            "",
            self._toggle_fullscreen,
            style="glass",
            font_size=14,
        )
        self.continue_btn = Button(
            pygame.Rect(self.card_rect.centerx - 216, 388, 208, 48),
            "Continue",
            self._click_continue,
            style="gold",
            font_size=17,
        )
        self.play_btn = Button(
            pygame.Rect(self.card_rect.centerx + 8, 388, 208, 48),
            "Play Now",
            self._click_play,
            style="gold",
            font_size=17,
        )

        sec_y = 454
        btn_w = 152
        btn_gap = 14
        row_w = btn_w * 3 + btn_gap * 2
        start_x = (VIEWPORT_W - row_w) // 2
        self.stages_btn = Button(
            pygame.Rect(start_x, sec_y, btn_w, 40),
            "Stages",
            self._open_levels,
            style="glass",
            font_size=14,
        )
        self.story_btn = Button(
            pygame.Rect(start_x + (btn_w + btn_gap), sec_y, btn_w, 40),
            "Story",
            self._click_story,
            style="glass",
            font_size=14,
        )
        self.exit_btn = Button(
            pygame.Rect(start_x + 2 * (btn_w + btn_gap), sec_y, btn_w, 40),
            "Exit",
            self._click_exit,
            style="danger",
            font_size=14,
        )

        self._vignette_surf: pygame.Surface | None = None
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
            self.continue_btn.rect = pygame.Rect(self.card_rect.centerx - 216, 388, 208, 48)
            self.play_btn.rect = pygame.Rect(self.card_rect.centerx + 8, 388, 208, 48)
            self.play_btn.text = "New Game"
        else:
            self.play_btn.rect = pygame.Rect(self.card_rect.centerx - 120, 388, 240, 50)
            self.play_btn.text = "Play Now"
        self.settings_modal.refresh()

    def _click_play(self) -> None:
        self.audio.play_sfx("button")
        self.on_play_new()

    def _click_continue(self) -> None:
        self.audio.play_sfx("button")
        self.on_continue()

    def _click_story(self) -> None:
        self.audio.play_sfx("button")
        self.on_story()

    def _click_exit(self) -> None:
        self.audio.play_sfx("button")
        if self.on_exit is not None:
            self.on_exit()
        else:
            pygame.event.post(pygame.event.Event(pygame.QUIT))

    def _open_levels(self) -> None:
        self.audio.play_sfx("button")
        self.level_select.open()

    def _open_settings(self) -> None:
        self.settings_modal.open()

    def _toggle_fullscreen(self) -> None:
        self.audio.play_sfx("button")
        if self._on_toggle_fullscreen is not None:
            self._on_toggle_fullscreen()

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if self.level_select.visible:
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_p):
                self.level_select.visible = False
                return True
            return self.level_select.handle_event(event, mouse_pos)
        if self.settings_modal.is_open:
            return self.settings_modal.handle_event(event, mouse_pos)

        for btn in (
            self.fullscreen_btn,
            self.settings_btn,
            self.continue_btn,
            self.play_btn,
            self.stages_btn,
            self.story_btn,
            self.exit_btn,
        ):
            if btn.handle_event(event, mouse_pos):
                return True
        return False

    def update(self, delta: float, mouse_pos: tuple[int, int]) -> None:
        self._bob_t += delta
        if self.level_select.visible:
            self.level_select.update(mouse_pos)
            return
        if self.settings_modal.is_open:
            self.settings_modal.update(delta, mouse_pos)
            return
        for btn in (
            self.fullscreen_btn,
            self.settings_btn,
            self.continue_btn,
            self.play_btn,
            self.stages_btn,
            self.story_btn,
            self.exit_btn,
        ):
            btn.update_hover(mouse_pos)

    def _draw_menu_ambience(self, surface: pygame.Surface, assets: AssetManager) -> None:
        tile = assets.get_scaled("sprites/tile_block.png", 40, 40)
        floor_y = 624
        for y in range(floor_y, VIEWPORT_H, 40):
            for x in range(0, VIEWPORT_W, 40):
                surface.blit(tile, (x, y))
        pygame.draw.line(surface, (222, 178, 76), (0, floor_y), (VIEWPORT_W, floor_y), 3)

        for gap in self._menu_gaps:
            elapsed = (self._bob_t + gap["phase"]) % gap["period"]
            active_time = gap["period"] * 0.5
            if elapsed >= active_time:
                continue
            open_amount = min(1.0, elapsed / 0.4, (active_time - elapsed) / 0.45)
            open_width = int(gap["width"] * max(0.0, open_amount))
            if open_width < 2:
                continue
            gap_x = int(gap["x"] + (gap["width"] - open_width) * 0.5)
            hole = pygame.Surface((open_width, VIEWPORT_H - floor_y), pygame.SRCALPHA)
            hole.fill((12, 16, 25, int(238 * open_amount)))
            edge_color = (242, 112, 69, int(235 * open_amount))
            pygame.draw.line(hole, edge_color, (0, 0), (open_width - 1, 0), 3)
            pygame.draw.line(hole, edge_color, (0, 0), (0, hole.get_height()), 2)
            pygame.draw.line(
                hole,
                edge_color,
                (open_width - 1, 0),
                (open_width - 1, hole.get_height()),
                2,
            )
            surface.blit(hole, (gap_x, floor_y))

        for effect in self._menu_effects:
            elapsed = (self._bob_t + effect["phase"]) % effect["period"]
            active_time = effect["period"] * effect.get("duty", 0.68)
            if elapsed >= active_time:
                continue

            fade_in = min(1.0, elapsed / 0.38)
            fade_out = min(1.0, (active_time - elapsed) / 0.6)
            alpha = int(188 * min(fade_in, fade_out))
            kind = effect["kind"]
            count = effect.get("count", 1)

            if kind == "gear":
                if alpha <= 0:
                    continue
                gear = assets.get_scaled("sprites/golden_gear.png", 32, 32)
                gear = pygame.transform.rotate(gear, self._bob_t * 52.0 + effect["phase"] * 18.0)
                gear.set_alpha(alpha)
                bob = math.sin(self._bob_t * 2.2 + effect["phase"]) * 8.0
                surface.blit(
                    gear,
                    gear.get_rect(center=(int(effect["x"]), int(effect["y"] + bob))),
                )
                continue

            for i in range(count):
                reveal = min(1.0, max(0.0, (elapsed - i * 0.10) / 0.3))
                tile_alpha = int(alpha * reveal)
                if tile_alpha <= 0:
                    continue

                if kind == "wall":
                    x = effect["x"]
                    y = effect["y"] + (count - 1 - i) * 34 + int(8 * (1.0 - reveal))
                elif kind == "stairs":
                    x = effect["x"] + i * 34 * effect["direction"]
                    y = effect["y"] - i * 34 + int(8 * (1.0 - reveal))
                else:
                    x = effect["x"] + i * 34
                    y = effect["y"] + int(8 * (1.0 - reveal))

                block = assets.get_scaled("sprites/tile_block.png", 34, 34).copy()
                block.set_alpha(tile_alpha)
                surface.blit(block, (int(x), int(y)))
                if kind == "platform":
                    accent = pygame.Surface((30, 3), pygame.SRCALPHA)
                    accent.fill((67, 205, 226, tile_alpha))
                    surface.blit(accent, (int(x) + 2, int(y)))

            if kind == "spike_platform" and alpha > 0:
                spike = assets.get_scaled("sprites/spike.png", 120, 22).copy()
                spike.set_alpha(alpha)
                center_x = effect["x"] + count * 17
                surface.blit(spike, spike.get_rect(midbottom=(center_x, effect["y"] + 2)))

    def _get_vignette(self) -> pygame.Surface:
        if self._vignette_surf is not None:
            return self._vignette_surf
        # Build silky smooth low-res atmospheric glow + vignette and upscale smoothly (zero hard edges!)
        gw, gh = 96, 54
        low = pygame.Surface((gw, gh), pygame.SRCALPHA)
        for yy in range(gh):
            ny = (yy + 0.5) / gh
            for xx in range(gw):
                nx = (xx + 0.5) / gw
                # Soft warm golden halo behind Vault Crest (cx=0.5, cy=0.21)
                gx = (nx - 0.5) / 0.24
                gy = (ny - 0.21) / 0.26
                gd = max(0.0, 1.0 - (gx * gx + gy * gy))
                halo_a = int(gd * gd * 58)
                # Smooth elliptical edge vignette
                ex = (nx - 0.5) / 0.58
                ey = (ny - 0.44) / 0.62
                ed = math.sqrt(ex * ex + ey * ey)
                vig_t = max(0.0, min(1.0, (ed - 0.35) / 0.78))
                vig_a = int(vig_t * vig_t * 145)
                # Gentle dark cushion behind logo + button cluster (cx=0.5, cy=0.54)
                sx = (nx - 0.5) / 0.27
                sy = (ny - 0.54) / 0.24
                sd = max(0.0, 1.0 - (sx * sx + sy * sy))
                scrim_a = int(sd * sd * 96)
                dark_a = min(220, vig_a + scrim_a)
                if dark_a > halo_a:
                    low.set_at((xx, yy), (10, 13, 20, dark_a))
                elif halo_a > 0:
                    low.set_at((xx, yy), (246, 204, 96, halo_a))
        self._vignette_surf = pygame.transform.smoothscale(low, (VIEWPORT_W, VIEWPORT_H))
        return self._vignette_surf

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        bg = assets.get_scaled("backgrounds/arena_bg.png", VIEWPORT_W, VIEWPORT_H)
        surface.blit(bg, (0, 0))
        _draw_dim_backdrop(surface, 62)
        self._draw_menu_ambience(surface, assets)
        surface.blit(self._get_vignette(), (0, 0))

        # Explorer standing on the left stone vault floor, gazing toward the crest
        exp_raw = assets.get_scaled("sprites/explorer.png", 68, 92)
        exp_bob = int(round(math.sin(self._bob_t * 2.1) * 2.0))
        exp_rect = exp_raw.get_rect(midbottom=(192, 626 + exp_bob))
        exp_shadow = pygame.Surface((56, 12), pygame.SRCALPHA)
        pygame.draw.ellipse(exp_shadow, (6, 8, 14, 120), exp_shadow.get_rect())
        surface.blit(exp_shadow, exp_shadow.get_rect(center=(192, 625)))
        surface.blit(exp_raw, exp_rect)

        f_btn = assets.get_font("display", 14)

        # Beveled top-right Fullscreen & Settings icon buttons
        self.fullscreen_btn.render(surface, f_btn)
        fr = self.fullscreen_btn.rect
        fc = (242, 206, 98) if self.fullscreen_btn.hovered else (206, 214, 228)
        cx_f, cy_f = fr.center
        is_fs = bool(self._get_fullscreen()) if self._get_fullscreen is not None else False
        off = 8
        arm = 4
        for sx in (-1, 1):
            for sy in (-1, 1):
                px_f = cx_f + sx * off
                py_f = cy_f + sy * off
                if is_fs:
                    # Inward corners hint to exit fullscreen
                    cx_in = px_f - sx * arm
                    cy_in = py_f - sy * arm
                    pygame.draw.line(surface, fc, (cx_in, cy_in), (cx_in, py_f - sy), 2)
                    pygame.draw.line(surface, fc, (cx_in, cy_in), (px_f - sx, cy_in), 2)
                else:
                    # Outward corners hint to enter fullscreen
                    pygame.draw.line(surface, fc, (px_f, py_f), (px_f - sx * arm, py_f), 2)
                    pygame.draw.line(surface, fc, (px_f, py_f), (px_f, py_f - sy * arm), 2)

        self.settings_btn.render(surface, f_btn)
        gear_sp = assets.get_scaled("sprites/golden_gear.png", 20, 20)
        if self.settings_btn.hovered:
            gear_sp = pygame.transform.rotate(gear_sp, self._bob_t * 75.0)
        surface.blit(gear_sp, gear_sp.get_rect(center=self.settings_btn.rect.center))

        # Frameless hero centerpiece: Vault Crest with orbiting Trap Squad
        art_y = 144
        cx = VIEWPORT_W // 2
        agents = [
            ("sprites/agent_spike.png", 86, 62),
            ("sprites/agent_wall.png", 84, 54),
            ("sprites/agent_hole.png", 84, 52),
        ]
        behind_door = []
        in_front = []
        for i, (path, w, h) in enumerate(agents):
            angle = self._bob_t * 0.72 + i * math.tau / len(agents)
            depth = math.sin(angle)
            sprite = assets.get_scaled(path, w, h)
            sprite_x = cx + math.cos(angle) * 116
            sprite_y = art_y + depth * 42
            item = (sprite, (int(round(sprite_x)), int(round(sprite_y))))
            if depth < 0:
                behind_door.append(item)
            else:
                in_front.append(item)

        for sprite, center in behind_door:
            surface.blit(sprite, sprite.get_rect(center=center))

        # Soft golden aura halo behind Vault Crest
        halo = pygame.Surface((180, 180), pygame.SRCALPHA)
        pygame.draw.circle(halo, (250, 208, 96, 34), (90, 90), 82)
        pygame.draw.circle(halo, (250, 224, 138, 48), (90, 90), 58)
        surface.blit(halo, halo.get_rect(center=(cx, art_y)))

        door = assets.get_scaled("sprites/vault_crest.png", 104, 104)
        surface.blit(door, door.get_rect(center=(cx, art_y)))

        for sprite, center in in_front:
            surface.blit(sprite, sprite.get_rect(center=center))

        # Bold metallic LilitaOne hero logo with decorative brass divider
        f_title = assets.get_font("title", 64)
        draw_hero_title(surface, "TRUST-ISSUES", f_title, (cx, 272), rule_half_w=172)

        # Crisp tagline directly under the brass flourish (no giant box!)
        f_sub = assets.get_font("body", 16)
        draw_outlined_text(
            surface,
            "Outsmart the Adaptive AI Trap Squad across the Shifting Vault",
            f_sub,
            (236, 226, 204),
            (12, 14, 20),
            (cx, 336),
            center=True,
            outline_px=1,
        )

        f_cta = assets.get_font("display", 17)
        self.continue_btn.render(surface, f_cta)
        self.play_btn.render(surface, f_cta)
        for btn in (self.stages_btn, self.story_btn, self.exit_btn):
            btn.render(surface, f_btn)

        self.settings_modal.render(surface, assets)
        self.level_select.render(surface, assets)


class StoryIntroScreen:
    """4-page skippable Story Prologue introducing the Shifting Vault and Trap Squad."""

    BEATS: list[dict[str, Any]] = [
        {
            "title": "THE SHIFTING VAULT",
            "speaker": "Prologue - Act I",
            "accent": (250, 204, 61),
            "body": (
                "Equipped with a bright yellow trench coat and oversized goggles, our nimble explorer "
                "slips into the legendary Shifting Vault—where 18 lost Golden Gears wait behind "
                "deceptive stonework."
            ),
            "images": ["sprites/explorer.png", "sprites/vault_crest.png", "sprites/golden_gear.png"],
        },
        {
            "title": "THE TRAP SQUAD",
            "speaker": "Spike, Wall & Hole Agents",
            "accent": (242, 92, 79),
            "body": (
                "Guarding the six chambers are three mischievous AI Trap Agents: Spike, Wall, and Hole. "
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
    """Victory & Epilogue screen shown after clearing Level 6."""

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
        self._stats_anim_t = 0.0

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
            "Stages",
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

    def start_stats_animation(self) -> None:
        self._stats_anim_t = 0.0

    def update(self, mouse_pos: tuple[int, int], delta: float = 0.0) -> None:
        self._stats_anim_t += delta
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

        progress = _result_progress(self._stats_anim_t)
        shown_deaths = _count_down_result(self.game_state.deaths, progress, 5)
        shown_time = self.game_state.elapsed_time + math.ceil(18 * (1.0 - progress))
        t_elapsed = self.game_state.format_time(shown_time)
        stats = f"Total Deaths: {shown_deaths}   |   Total Time: {t_elapsed}"
        s_surf = f_body.render(stats, True, TEXT_LIGHT)
        surface.blit(s_surf, s_surf.get_rect(center=(cx, self.card_rect.y + 132)))

        shown_total_gears = _count_up_result(total_gears, progress)
        g_surf = f_gear.render(
            f"Golden Gears Found: {shown_total_gears} / {TOTAL_GEARS}", True, (250, 219, 87)
        )
        surface.blit(g_surf, g_surf.get_rect(center=(cx, self.card_rect.y + 170)))

        stage_stats = self.game_state.get_level_stat(self.game_state.current_level)
        stage_deaths = _count_down_result(self.game_state.level_deaths, progress, 5)
        stage_time = self.game_state.format_time(
            self.game_state.level_elapsed_time + math.ceil(18 * (1.0 - progress))
        )
        stage_gears = _count_up_result(self.game_state.last_level_gear_count, progress)
        stage_summary = (
            f"Stage {self.game_state.current_level}: {stage_time}   |   "
            f"Gears: {stage_gears}/{GEARS_PER_LEVEL}   |   "
            f"Deaths: {stage_deaths}"
        )
        s_summary = f_body.render(stage_summary, True, TEXT_LIGHT)
        surface.blit(s_summary, s_summary.get_rect(center=(cx, self.card_rect.y + 206)))
        if self.game_state.last_level_new_record:
            record = "NEW RECORD!"
            record_color = (108, 235, 178)
        else:
            record_time = self.game_state.format_time(float(stage_stats.get("bestTime", -1.0)))
            record_gears = int(stage_stats.get("bestGears", 0))
            record_deaths = int(stage_stats.get("bestDeaths", 0))
            record = (
                f"Best Stage: {record_gears}/{GEARS_PER_LEVEL} Gears   |   "
                f"{record_time}   |   {record_deaths} Deaths"
            )
            record_color = TEXT_MUTED
        s_record = f_body.render(record, True, record_color)
        surface.blit(s_record, s_record.get_rect(center=(cx, self.card_rect.y + 232)))

        award_gears = set(self.game_state.last_level_rating_gears)
        _draw_rating_gears(
            surface,
            assets,
            (cx, self.card_rect.y + 254),
            len(award_gears),
            size=25,
        )

        ep_rect = pygame.Rect(self.card_rect.x + 36, self.card_rect.y + 294, self.card_rect.w - 72, 104)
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
        ey = ep_rect.y + 10
        for line in wrap_text(ep_txt, f_body, ep_rect.w - 36):
            surface.blit(f_body.render(line, True, TEXT_LIGHT), (ep_rect.x + 18, ey))
            ey += 25

        self.again_btn.render(surface, assets.get_font("display", 16))
        self.levels_btn.render(surface, assets.get_font("display", 15))
        self.menu_btn.render(surface, assets.get_font("display", 15))
        self.level_select.render(surface, assets)


class LevelClearScreen:
    """Stage-clear screen shown before moving to the next stage."""

    def __init__(self, game_state: GameState, audio: AudioManager, on_next, on_replay, on_main_menu) -> None:
        self.game_state = game_state
        self.audio = audio
        self.on_next = on_next
        self.on_replay = on_replay
        self.on_main_menu = on_main_menu
        self.card_rect = pygame.Rect((VIEWPORT_W - 820) // 2, 70, 820, 580)
        self._stats_anim_t = 0.0
        btn_y = self.card_rect.bottom - 60
        self.next_btn = Button(
            pygame.Rect(self.card_rect.x + 74, btn_y, 200, 42),
            "Next Stage",
            self._next_stage,
            style="gold",
            font_size=16,
        )
        self.replay_btn = Button(
            pygame.Rect(self.card_rect.x + 310, btn_y, 200, 42),
            "Replay Stage",
            self._replay_stage,
            style="glass",
            font_size=16,
        )
        self.menu_btn = Button(
            pygame.Rect(self.card_rect.x + 546, btn_y, 200, 42),
            "Main Menu",
            self._main_menu,
            style="glass",
            font_size=16,
        )

    def _next_stage(self) -> None:
        self.audio.play_sfx("button")
        self.on_next()

    def _replay_stage(self) -> None:
        self.audio.play_sfx("button")
        self.on_replay()

    def _main_menu(self) -> None:
        self.audio.play_sfx("button")
        self.on_main_menu()

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        for btn in (self.next_btn, self.replay_btn, self.menu_btn):
            if btn.handle_event(event, mouse_pos):
                return True
        return False

    def start_stats_animation(self) -> None:
        self._stats_anim_t = 0.0

    def update(self, mouse_pos: tuple[int, int], delta: float = 0.0) -> None:
        self._stats_anim_t += delta
        self.next_btn.update_hover(mouse_pos)
        self.replay_btn.update_hover(mouse_pos)
        self.menu_btn.update_hover(mouse_pos)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        bg = assets.get_scaled("backgrounds/arena_bg.png", VIEWPORT_W, VIEWPORT_H)
        surface.blit(bg, (0, 0))
        _draw_dim_backdrop(surface, 135)
        draw_glass_panel(surface, self.card_rect, PANEL_BG, PANEL_BORDER, radius=12)

        level = self.game_state.current_level
        info = self.game_state.get_level_info(level)
        f_title = assets.get_font("display", 38)
        f_stage = assets.get_font("display", 21)
        f_body = assets.get_font("body", 16)
        f_stat = assets.get_font("display", 18)

        draw_outlined_text(
            surface,
            "STAGE CLEARED!",
            f_title,
            GOLD_ACCENT,
            (13, 18, 25),
            (self.card_rect.centerx, self.card_rect.y + 48),
            center=True,
        )
        stage = f"Stage {level}: {info.get('name', '')}"
        stage_surf = f_stage.render(stage, True, TEXT_LIGHT)
        surface.blit(stage_surf, stage_surf.get_rect(center=(self.card_rect.centerx, self.card_rect.y + 92)))

        stat_box = pygame.Rect(self.card_rect.x + 38, self.card_rect.y + 122, self.card_rect.w - 76, 98)
        draw_glass_panel(surface, stat_box, SUBPANEL_BG, SUBPANEL_BORDER, radius=9, top_accent=False)
        progress = _result_progress(self._stats_anim_t)
        shown_time = self.game_state.level_elapsed_time + math.ceil(18 * (1.0 - progress))
        shown_gears = _count_up_result(self.game_state.last_level_gear_count, progress)
        shown_deaths = _count_down_result(self.game_state.level_deaths, progress, 5)
        stats = [
            ("TIME", self.game_state.format_time(shown_time)),
            ("GEARS", f"{shown_gears} / {GEARS_PER_LEVEL}"),
            ("DEATHS", str(shown_deaths)),
        ]
        stat_w = stat_box.w // 3
        for i, (label, value) in enumerate(stats):
            stat_x = stat_box.x + stat_w * i + stat_w // 2
            label_surf = f_body.render(label, True, TEXT_MUTED)
            val_surf = f_stat.render(value, True, GOLD_ACCENT if label == "GEARS" else TEXT_LIGHT)
            surface.blit(label_surf, label_surf.get_rect(center=(stat_x, stat_box.y + 30)))
            surface.blit(val_surf, val_surf.get_rect(center=(stat_x, stat_box.y + 68)))

        max_deaths, max_time = LEVEL_GEAR_THRESHOLDS[level - 1]
        award_gears = set(self.game_state.last_level_rating_gears)
        _draw_rating_gears(
            surface,
            assets,
            (self.card_rect.centerx, self.card_rect.y + 270),
            len(award_gears),
            size=58,
        )
        objective_rect = pygame.Rect(
            self.card_rect.x + 60,
            self.card_rect.y + 312,
            self.card_rect.w - 120,
            158,
        )
        draw_glass_panel(
            surface,
            objective_rect,
            SUBPANEL_BG,
            SUBPANEL_BORDER,
            radius=9,
            top_accent=False,
        )
        objectives = [
            (True, "Clear the level"),
            ("silver" in award_gears, "Collect all 3 level gears"),
            (
                "gold" in award_gears,
                f"Finish within {self.game_state.format_time(max_time)} with "
                f"{max_deaths} {'death' if max_deaths == 1 else 'deaths'} or fewer",
            ),
        ]
        for i, (completed, description) in enumerate(objectives):
            color = (103, 226, 151) if completed else (238, 105, 105)
            y = objective_rect.y + 25 + i * 34
            desc_surf = f_body.render(description, True, color)
            surface.blit(desc_surf, (objective_rect.x + 20, y))
            mark_x = objective_rect.right - 30
            if completed:
                pygame.draw.line(surface, color, (mark_x - 8, y + 9), (mark_x - 2, y + 15), 3)
                pygame.draw.line(surface, color, (mark_x - 2, y + 15), (mark_x + 9, y + 2), 3)
            else:
                pygame.draw.line(surface, color, (mark_x - 7, y + 4), (mark_x + 7, y + 18), 3)
                pygame.draw.line(surface, color, (mark_x + 7, y + 4), (mark_x - 7, y + 18), 3)

        if self.game_state.last_level_new_record:
            rec = f_stage.render("NEW RECORD!", True, (108, 235, 178))
            surface.blit(rec, rec.get_rect(center=(self.card_rect.centerx, objective_rect.bottom - 16)))

        self.next_btn.render(surface, assets.get_font("display", 16))
        self.replay_btn.render(surface, assets.get_font("display", 16))
        self.menu_btn.render(surface, assets.get_font("display", 16))
