"""Full UI screens & modals: StoryIntroScreen, LevelSelectModal, PauseOverlay, VictoryScreen."""

from __future__ import annotations

import math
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
from ..math_utils import clamp, clampi, ease_out_back, ease_out_cubic, lerpf
from .vault_backdrop import VaultAtmosphere, make_radial_glow_rgb
from .widgets import Button, draw_glass_panel, draw_outlined_text, wrap_text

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


_RATING_GEAR_CACHE: dict[tuple[str, bool, int], pygame.Surface] = {}
_RATING_GEAR_CACHE_MAX = 64

_MEDAL_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]]] = {
    # (main_fill, dark_rim, highlight)
    "bronze": ((212, 134, 72), (112, 62, 26), (248, 194, 142)),
    "silver": ((196, 210, 226), (98, 112, 132), (242, 248, 255)),
    "gold": ((252, 212, 74), (148, 96, 18), (255, 246, 184)),
}


def _build_medal_surface(assets: AssetManager, tier: str, earned: bool, size: int) -> pygame.Surface:
    sz = max(12, int(size))
    key = (tier, earned, sz)
    cached = _RATING_GEAR_CACHE.get(key)
    if cached is not None:
        return cached

    pad = max(4, sz // 6)
    canvas = pygame.Surface((sz + pad * 2, sz + pad * 2), pygame.SRCALPHA)
    cx = canvas.get_width() // 2
    cy = canvas.get_height() // 2

    raw_gear = assets.get_image("sprites/golden_gear.png")
    gear_mask = pygame.mask.from_surface(raw_gear)

    if earned:
        fill_col, rim_col, hi_col = _MEDAL_PALETTES.get(tier, _MEDAL_PALETTES["gold"])
    else:
        fill_col, rim_col, hi_col = (54, 60, 74), (36, 40, 52), (78, 86, 104)

    # Soft grounded drop shadow
    sh = gear_mask.to_surface(setcolor=(6, 8, 14, 140), unsetcolor=(0, 0, 0, 0))
    sh = pygame.transform.smoothscale(sh, (sz, sz))
    canvas.blit(sh, sh.get_rect(center=(cx, cy + max(2, sz // 22))))

    # Dark metallic rim silhouette slightly larger behind face
    rim_sz = sz + max(2, sz // 18)
    rim = gear_mask.to_surface(setcolor=(*rim_col, 255), unsetcolor=(0, 0, 0, 0))
    rim = pygame.transform.smoothscale(rim, (rim_sz, rim_sz))
    canvas.blit(rim, rim.get_rect(center=(cx, cy)))

    # Main metallic body with subtle top-to-bottom shading gradient
    body = gear_mask.to_surface(setcolor=(255, 255, 255, 255), unsetcolor=(0, 0, 0, 0))
    body = pygame.transform.smoothscale(body, (sz, sz))
    grad = pygame.Surface((sz, sz), pygame.SRCALPHA)
    top_rgb = (
        min(255, int(fill_col[0] * 0.72 + hi_col[0] * 0.28)),
        min(255, int(fill_col[1] * 0.72 + hi_col[1] * 0.28)),
        min(255, int(fill_col[2] * 0.72 + hi_col[2] * 0.28)),
    )
    bot_rgb = (
        max(0, int(fill_col[0] * 0.68 + rim_col[0] * 0.32)),
        max(0, int(fill_col[1] * 0.68 + rim_col[1] * 0.32)),
        max(0, int(fill_col[2] * 0.68 + rim_col[2] * 0.32)),
    )
    denom = max(1, sz - 1)
    for yy in range(sz):
        t = yy / denom
        c = (
            int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t),
            int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t),
            int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t),
            255,
        )
        pygame.draw.line(grad, c, (0, yy), (sz, yy))
    grad.blit(body, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    canvas.blit(grad, grad.get_rect(center=(cx, cy)))

    # Hub ring + recessed dark axle center
    hub_outer = max(3, int(sz * 0.27))
    hub_inner = max(1, int(sz * 0.14))
    pygame.draw.circle(canvas, rim_col, (cx, cy), hub_outer)
    pygame.draw.circle(canvas, hi_col if earned else fill_col, (cx, cy), max(2, hub_outer - 1), width=1)
    pygame.draw.circle(canvas, (18, 22, 32) if earned else (32, 36, 46), (cx, cy), hub_inner)

    # Single crisp 4-point star glint positioned on top-right rim (zero overlap between medals)
    if earned and sz >= 40:
        r = sz * 0.5
        gx = int(round(cx + r * 0.58))
        gy = int(round(cy - r * 0.58))
        arm = max(5, sz // 8)
        diamond = [
            (gx, gy - arm),
            (gx + 2, gy - 2),
            (gx + arm, gy),
            (gx + 2, gy + 2),
            (gx, gy + arm),
            (gx - 2, gy + 2),
            (gx - arm, gy),
            (gx - 2, gy - 2),
        ]
        pygame.draw.polygon(canvas, (255, 250, 228, 240), diamond)

    if len(_RATING_GEAR_CACHE) >= _RATING_GEAR_CACHE_MAX:
        _RATING_GEAR_CACHE.clear()
    _RATING_GEAR_CACHE[key] = canvas
    return canvas


def _draw_rating_gear(surface, assets, center, tier, earned, size=22, scale=1.0):
    medal = _build_medal_surface(assets, tier, earned, size)
    if abs(scale - 1.0) > 0.02:
        mw = max(4, int(round(medal.get_width() * scale)))
        mh = max(4, int(round(medal.get_height() * scale)))
        medal = pygame.transform.smoothscale(medal, (mw, mh))
    surface.blit(medal, medal.get_rect(center=center))


def _draw_rating_gears(surface, assets, center, count, size=22):
    count = max(0, min(3, count))
    if count == 0:
        return
    tiers = ("bronze", "silver", "gold")
    spacing = int(size * 1.18)
    start_x = center[0] - (count - 1) * spacing // 2
    for i in range(count):
        _draw_rating_gear(
            surface,
            assets,
            (start_x + i * spacing, center[1]),
            tiers[i],
            True,
            size=size,
        )


def _draw_rating_medal_slots(
    surface: pygame.Surface,
    assets: AssetManager,
    center: tuple[int, int],
    earned_tiers: set[str],
    size: int = 54,
    spacing: int | None = None,
    anim_t: float | None = None,
    show_labels: bool = False,
) -> None:
    """Draw all 3 distinct Bronze / Silver / Gold medal slots with optional staggered pop-in."""
    tiers = ("bronze", "silver", "gold")
    sp = spacing if spacing is not None else int(size * 1.56)
    start_x = center[0] - sp
    f_lbl = assets.get_font("display", 11) if show_labels else None
    for i, tier in enumerate(tiers):
        earned = tier in earned_tiers
        scale = 1.0
        if anim_t is not None and anim_t < 1.2:
            t_local = clamp((anim_t - i * 0.18) / 0.34, 0.0, 1.0)
            if earned:
                scale = max(0.05, ease_out_back(t_local)) if t_local > 0.01 else 0.05
            else:
                scale = 0.85 + 0.15 * ease_out_cubic(t_local)
        pos = (start_x + i * sp, center[1])
        _draw_rating_gear(surface, assets, pos, tier, earned, size=size, scale=scale)
        if f_lbl is not None:
            col = _MEDAL_PALETTES[tier][0] if earned else (156, 164, 182)
            ls = f_lbl.render(tier.upper(), True, col)
            surface.blit(ls, ls.get_rect(center=(pos[0], pos[1] + size // 2 + 16)))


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
        self._focus_idx: int = 0
        self._badge_gear_surf: pygame.Surface | None = None
        self.refresh()

    def _sync_focus(self) -> None:
        max_idx = max(0, min(self.game_state.unlocked_level, NUM_LEVELS) - 1)
        self._focus_idx = clampi(self._focus_idx, 0, max_idx)
        for idx, (_lvl, btn) in enumerate(self._stage_buttons):
            btn.focused = idx == self._focus_idx and not btn.disabled

    def open(self) -> None:
        self.refresh()
        self._focus_idx = max(0, min(self.game_state.unlocked_level - 1, NUM_LEVELS - 1))
        self._sync_focus()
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
        self._sync_focus()

    def _pick(self, lvl: int) -> None:
        self.audio.play_sfx("button")
        self.visible = False
        self.on_select_level(lvl)

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.visible:
            return False
        if event.type == pygame.KEYDOWN:
            max_idx = max(0, min(self.game_state.unlocked_level, NUM_LEVELS) - 1)
            if event.key in (pygame.K_ESCAPE, pygame.K_p):
                self.close()
                return True
            if event.key in (pygame.K_LEFT, pygame.K_a):
                if self._focus_idx > 0:
                    self._focus_idx -= 1
                    self._sync_focus()
                return True
            if event.key in (pygame.K_RIGHT, pygame.K_d):
                if self._focus_idx < max_idx:
                    self._focus_idx += 1
                    self._sync_focus()
                return True
            if event.key in (pygame.K_UP, pygame.K_w):
                if self._focus_idx - 3 >= 0:
                    self._focus_idx -= 3
                    self._sync_focus()
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s):
                if self._focus_idx + 3 <= max_idx:
                    self._focus_idx += 3
                    self._sync_focus()
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                if 0 <= self._focus_idx < len(self._stage_buttons):
                    _lvl, target_btn = self._stage_buttons[self._focus_idx]
                    if not target_btn.disabled and target_btn.on_click is not None:
                        target_btn.on_click()
                return True
        if event.type == pygame.MOUSEMOTION:
            for idx, (_lvl, btn) in enumerate(self._stage_buttons):
                if not btn.disabled and btn.rect.collidepoint(mouse_pos):
                    self._focus_idx = idx
                    self._sync_focus()
                    break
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
        self._sync_focus()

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

        gt = f"{self.game_state.get_total_earned_stars()} / {NUM_LEVELS * 3} Medals"
        gt_surf = f_mono.render(gt, True, GOLD_ACCENT)
        badge_w = max(164, 62 + gt_surf.get_width() + 14)
        gear_badge = pygame.Rect(self.close_btn.rect.x - 12 - badge_w, self.card_rect.y + 18, badge_w, 34)
        draw_glass_panel(surface, gear_badge, (20, 25, 36, 235), (214, 173, 76, 185), radius=8)
        if self._badge_gear_surf is None:
            raw_badge_gear = assets.get_image("sprites/golden_gear.png")
            masked = pygame.mask.from_surface(raw_badge_gear).to_surface(
                setcolor=(255, 213, 69, 255), unsetcolor=(0, 0, 0, 0)
            )
            self._badge_gear_surf = pygame.transform.smoothscale(masked, (13, 13))
        badge_gear = self._badge_gear_surf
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
        set_h = 564 if self.allow_reset else 496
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
        self.set_reduce_flash_btn = Button(
            pygame.Rect(self.set_rect.right - 138, self.set_rect.y + 258, 110, 34),
            "Off",
            self._toggle_reduce_flash,
            style="glass",
            font_size=14,
        )
        self.set_controls_btn = Button(
            pygame.Rect(self.set_rect.right - 138, self.set_rect.y + 306, 110, 34),
            "Configure",
            self._open_controls,
            style="glass",
            font_size=14,
        )
        self.set_tactics_btn = Button(
            pygame.Rect(self.set_rect.right - 138, self.set_rect.y + 354, 110, 34),
            "View",
            self._open_tactics,
            style="glass",
            font_size=14,
        )
        self.reset_ai_btn = Button(
            pygame.Rect(self.set_rect.right - 188, self.set_rect.y + 402, 160, 34),
            "Reset AI Memory",
            self._click_reset_ai,
            style="glass",
            accent=(71, 219, 250, 215),
            font_size=13,
        )
        self.reset_btn = Button(
            pygame.Rect(self.set_rect.x + 28, self.set_rect.y + 492, self.set_rect.w - 56, 40),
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

        self._set_rows: list[str] = [
            "sound",
            "music",
            "fullscreen",
            "shake",
            "reduce_flash",
            "controls",
            "tactics",
            "reset_ai",
        ]
        if self.allow_reset:
            self._set_rows.append("reset_progress")
        self._set_focus_idx: int = 0
        self._ctrl_rows: list[str] = [act for act, _lbl in KEY_ACTION_LABELS] + ["reset_defaults", "back"]
        self._ctrl_focus_idx: int = 0
        self._sync_set_focus()
        self._sync_ctrl_focus()

    def _row_button(self, row_id: str) -> Button | None:
        return {
            "fullscreen": self.set_fullscreen_btn,
            "shake": self.set_shake_btn,
            "reduce_flash": self.set_reduce_flash_btn,
            "controls": self.set_controls_btn,
            "tactics": self.set_tactics_btn,
            "reset_ai": self.reset_ai_btn,
            "reset_progress": self.reset_btn,
        }.get(row_id)

    def _sync_set_focus(self) -> None:
        self._set_focus_idx = clampi(self._set_focus_idx, 0, len(self._set_rows) - 1)
        focused_row = self._set_rows[self._set_focus_idx]
        for btn in (
            self.set_close_btn,
            self.set_fullscreen_btn,
            self.set_shake_btn,
            self.set_reduce_flash_btn,
            self.set_controls_btn,
            self.set_tactics_btn,
            self.reset_ai_btn,
            self.reset_btn,
        ):
            btn.focused = False
        target = self._row_button(focused_row)
        if target is not None and target.visible and not target.disabled:
            target.focused = True

    def _sync_ctrl_focus(self) -> None:
        self._ctrl_focus_idx = clampi(self._ctrl_focus_idx, 0, len(self._ctrl_rows) - 1)
        focused_id = self._ctrl_rows[self._ctrl_focus_idx]
        for btn in self._key_buttons.values():
            btn.focused = False
        self.ctrl_reset_btn.focused = False
        self.ctrl_close_btn.focused = False
        if focused_id in self._key_buttons:
            self._key_buttons[focused_id].focused = True
        elif focused_id == "reset_defaults":
            self.ctrl_reset_btn.focused = True
        elif focused_id == "back":
            self.ctrl_close_btn.focused = True

    @property
    def is_open(self):
        return self._settings_open or self._controls_open or self._tactics_open

    def open(self):
        self.audio.play_sfx("button")
        self._reset_armed = False
        self._ai_reset_status = ""
        self._set_focus_idx = 0
        self._sync_set_focus()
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
        rf_on = bool(getattr(self.game_state, "reduce_flash_enabled", False))
        self.set_reduce_flash_btn.text = "On" if rf_on else "Off"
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
        self._ctrl_focus_idx = 0
        self._sync_ctrl_focus()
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

    def _toggle_reduce_flash(self):
        self.audio.play_sfx("button")
        cur = bool(getattr(self.game_state, "reduce_flash_enabled", False))
        self.game_state.set_reduce_flash_enabled(not cur)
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
                if event.key == pygame.K_ESCAPE:
                    self._listening_action = None
                    self._key_warning = ""
                    self._key_warning_timer = 0.0
                    self.audio.play_sfx("button")
                    self.refresh()
                    return True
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

        if self._controls_open and event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w):
                self._ctrl_focus_idx = (self._ctrl_focus_idx - 1) % len(self._ctrl_rows)
                self._sync_ctrl_focus()
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s):
                self._ctrl_focus_idx = (self._ctrl_focus_idx + 1) % len(self._ctrl_rows)
                self._sync_ctrl_focus()
                return True
            if event.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
                fid = self._ctrl_rows[self._ctrl_focus_idx]
                if fid in self._key_buttons:
                    self._reset_single_key(fid)
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                fid = self._ctrl_rows[self._ctrl_focus_idx]
                if fid in self._key_buttons:
                    self._start_rebind(fid)
                elif fid == "reset_defaults":
                    self._reset_key_bindings()
                elif fid == "back":
                    self._close_controls()
                return True

        if self._settings_open and event.type == pygame.KEYDOWN:
            focused_row = self._set_rows[self._set_focus_idx]
            if event.key in (pygame.K_UP, pygame.K_w):
                self._set_focus_idx = (self._set_focus_idx - 1) % len(self._set_rows)
                self._sync_set_focus()
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s):
                self._set_focus_idx = (self._set_focus_idx + 1) % len(self._set_rows)
                self._sync_set_focus()
                return True
            if event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
                delta_v = -0.10 if event.key in (pygame.K_LEFT, pygame.K_a) else 0.10
                if focused_row == "sound":
                    nv = round(max(0.0, min(1.0, self.game_state.game_sound_volume + delta_v)), 2)
                    self.game_state.set_game_sound_volume(nv)
                    if self.game_state.game_sound_enabled:
                        self.audio.play_sfx("button")
                elif focused_row == "music":
                    nv = round(max(0.0, min(1.0, self.game_state.music_volume + delta_v)), 2)
                    self.game_state.set_music_volume(nv)
                elif focused_row == "fullscreen":
                    self._toggle_fullscreen()
                elif focused_row == "shake":
                    self._toggle_shake()
                elif focused_row == "reduce_flash":
                    self._toggle_reduce_flash()
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                if focused_row == "sound":
                    self._toggle_game_sound()
                elif focused_row == "music":
                    self._toggle_music()
                else:
                    btn = self._row_button(focused_row)
                    if btn is not None and btn.visible and not btn.disabled and btn.on_click is not None:
                        btn.on_click()
                return True

        if self._settings_open:
            if event.type == pygame.MOUSEMOTION and self._dragging_volume is None:
                sound_box = self.sound_icon_rect.union(self.sound_bar_rect).inflate(10, 14)
                music_box = self.music_icon_rect.union(self.music_bar_rect).inflate(10, 14)
                if sound_box.collidepoint(mouse_pos):
                    self._set_focus_idx = self._set_rows.index("sound")
                    self._sync_set_focus()
                elif music_box.collidepoint(mouse_pos):
                    self._set_focus_idx = self._set_rows.index("music")
                    self._sync_set_focus()
                else:
                    for idx, row_id in enumerate(self._set_rows):
                        btn = self._row_button(row_id)
                        if btn is not None and btn.visible and btn.rect.collidepoint(mouse_pos):
                            self._set_focus_idx = idx
                            self._sync_set_focus()
                            break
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
            if event.type == pygame.MOUSEMOTION:
                for idx, fid in enumerate(self._ctrl_rows):
                    if fid in self._key_buttons and self._key_buttons[fid].rect.collidepoint(mouse_pos):
                        self._ctrl_focus_idx = idx
                        self._sync_ctrl_focus()
                        break
                    if fid == "reset_defaults" and self.ctrl_reset_btn.rect.collidepoint(mouse_pos):
                        self._ctrl_focus_idx = idx
                        self._sync_ctrl_focus()
                        break
                    if fid == "back" and self.ctrl_close_btn.rect.collidepoint(mouse_pos):
                        self._ctrl_focus_idx = idx
                        self._sync_ctrl_focus()
                        break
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
                self.set_reduce_flash_btn,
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
                self.set_reduce_flash_btn,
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
            f_body.render("Reduce Flash", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 264)
        )
        surface.blit(
            f_body.render("Controls", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 312)
        )
        surface.blit(
            f_body.render("Vault Tactics", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 360)
        )
        surface.blit(
            f_body.render("AI Memory", True, TEXT_LIGHT), (self.set_rect.x + 28, self.set_rect.y + 408)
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
        focused_row = self._set_rows[self._set_focus_idx]
        if focused_row == "sound":
            s_box = self.sound_icon_rect.union(self.sound_bar_rect).inflate(10, 14)
            pygame.draw.rect(surface, (250, 218, 112), s_box, width=2, border_radius=8)
        elif focused_row == "music":
            m_box = self.music_icon_rect.union(self.music_bar_rect).inflate(10, 14)
            pygame.draw.rect(surface, (250, 218, 112), m_box, width=2, border_radius=8)
        self.set_fullscreen_btn.render(surface, assets.get_font("display", 13))
        self.set_shake_btn.render(surface, f_btn)
        self.set_reduce_flash_btn.render(surface, f_btn)
        self.set_controls_btn.render(surface, f_btn)
        self.set_tactics_btn.render(surface, f_btn)
        self.reset_ai_btn.render(surface, assets.get_font("display", 13))
        if self._ai_reset_status:
            f_status = assets.get_font("body", 12)
            st_surf = f_status.render(self._ai_reset_status, True, EMERALD_ACCENT)
            surface.blit(st_surf, (self.set_rect.x + 28, self.set_rect.y + 446))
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

        self.card_rect = pygame.Rect(46, 78, 376, 564)
        self._open_anim_t: float = 1.0
        self._scrim_cache: pygame.Surface | None = None
        cx = self.card_rect.x + 18
        cw = self.card_rect.w - 36
        hw = (cw - 12) // 2

        self.resume_btn = Button(
            pygame.Rect(cx, 272, cw, 44), "Resume", on_resume, style="gold", font_size=16
        )
        self.restart_btn = Button(
            pygame.Rect(cx, 326, cw, 40), "Restart Stage", on_restart, style="glass", font_size=15
        )
        self.settings_btn = Button(
            pygame.Rect(cx, 376, cw, 40),
            "Settings",
            self._open_settings,
            style="glass",
            font_size=15,
        )

        self.ai_btn = Button(
            pygame.Rect(cx, 466, hw, 38),
            "AI View: Off",
            self._toggle_ai,
            style="glass",
            font_size=14,
        )
        self.bot_btn = Button(
            pygame.Rect(cx + hw + 12, 466, hw, 38),
            "Bot Player: Off",
            self._toggle_bot,
            style="glass",
            font_size=14,
        )

        self.menu_btn = Button(
            pygame.Rect(cx, 534, cw, 40), "Main Menu", on_main_menu, style="glass", font_size=15
        )

        self._buttons = [
            self.resume_btn,
            self.restart_btn,
            self.settings_btn,
            self.ai_btn,
            self.bot_btn,
            self.menu_btn,
        ]
        self._focus_idx: int = 0
        self._sync_focus()

    def _ensure_scrim(self) -> pygame.Surface:
        if self._scrim_cache is not None:
            return self._scrim_cache
        strip = pygame.Surface((VIEWPORT_W, 1), pygame.SRCALPHA)
        for x in range(VIEWPORT_W):
            if x <= 420:
                a = 232
            elif x <= 760:
                t = (x - 420) / 340.0
                a = int(lerpf(232.0, 74.0, t * t * (3.0 - 2.0 * t)))
            else:
                t = (x - 760) / float(VIEWPORT_W - 760)
                a = int(lerpf(74.0, 52.0, t))
            strip.set_at((x, 0), (6, 9, 16, a))
        self._scrim_cache = pygame.transform.scale(strip, (VIEWPORT_W, VIEWPORT_H))
        return self._scrim_cache

    def _sync_focus(self) -> None:
        self._focus_idx = clampi(self._focus_idx, 0, len(self._buttons) - 1)
        for idx, btn in enumerate(self._buttons):
            btn.focused = idx == self._focus_idx

    def open(self) -> None:
        self.visible = True
        self._open_anim_t = 0.0
        self._focus_idx = 0
        self._sync_focus()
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
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w):
                up_map = {0: 5, 1: 0, 2: 1, 3: 2, 4: 2, 5: 3}
                self._focus_idx = up_map.get(self._focus_idx, 0)
                self._sync_focus()
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s):
                down_map = {0: 1, 1: 2, 2: 3, 3: 5, 4: 5, 5: 0}
                self._focus_idx = down_map.get(self._focus_idx, 0)
                self._sync_focus()
                return True
            if event.key in (pygame.K_LEFT, pygame.K_a, pygame.K_RIGHT, pygame.K_d):
                if self._focus_idx in (3, 4):
                    self._focus_idx = 4 if self._focus_idx == 3 else 3
                    self._sync_focus()
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                btn = self._buttons[self._focus_idx]
                if not btn.disabled and btn.on_click is not None:
                    btn.on_click()
                return True
        if event.type == pygame.MOUSEMOTION:
            for idx, btn in enumerate(self._buttons):
                if btn.rect.collidepoint(mouse_pos):
                    self._focus_idx = idx
                    self._sync_focus()
                    break
        for btn in self._buttons:
            if btn.handle_event(event, mouse_pos):
                return True
        return True

    def update(self, mouse_pos: tuple[int, int], delta: float = 0.0) -> None:
        if not self.visible:
            return
        self._open_anim_t = min(1.0, self._open_anim_t + delta / 0.18)
        if self.settings_modal.is_open:
            self.settings_modal.update(delta, mouse_pos)
            return
        self._refresh_labels()
        for btn in self._buttons:
            btn.update_hover(mouse_pos)
        self._sync_focus()

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        if not self.visible:
            return
        # Left-to-right gradient scrim leaving frozen gameplay visible on the right
        scrim = self._ensure_scrim()
        slide_k = ease_out_cubic(self._open_anim_t)
        scrim.set_alpha(int(255 * slide_k))
        surface.blit(scrim, (0, 0))

        ox = int(round(-(1.0 - slide_k) * 56.0))
        rx = self.card_rect.x + ox
        edge_x = 446 + ox

        # Vertical brass edge rule framed cleanly to blade height
        pygame.draw.line(surface, (186, 148, 62), (edge_x, 82), (edge_x, 594), 2)
        for dy in (82, 594):
            d_pts = [(edge_x, dy - 6), (edge_x + 6, dy), (edge_x, dy + 6), (edge_x - 6, dy)]
            pygame.draw.polygon(surface, (248, 212, 102), d_pts)

        f_title = assets.get_font("display", 38)
        f_stage = assets.get_font("body", 16)
        f_sec = assets.get_font("display", 11)
        f_mono = assets.get_font("mono", 13)
        f_btn = assets.get_font("display", 15)

        draw_outlined_text(
            surface,
            "PAUSED",
            f_title,
            GOLD_ACCENT,
            (10, 14, 22),
            (rx + 18, 102),
            outline_px=3,
        )
        info = self.game_state.get_level_info(self.game_state.current_level)
        s1 = f"Stage {self.game_state.current_level}: {info.get('name', '')}"
        surface.blit(f_stage.render(s1, True, (214, 222, 236)), (rx + 20, 152))

        # 3-chip live run summary strip
        gears_cnt = self.game_state.get_level_collected_gear_count(self.game_state.current_level)
        time_str = self.game_state.format_time(self.game_state.level_elapsed_time)
        deaths_str = str(self.game_state.deaths)
        chips = [
            ("sprites/golden_gear.png", f"{gears_cnt}/{GEARS_PER_LEVEL}", GOLD_ACCENT),
            ("sprites/icon_timer.png", time_str, TEXT_LIGHT),
            ("sprites/icon_skull.png", deaths_str, (242, 128, 118)),
        ]
        chip_w = (self.card_rect.w - 36 - 16) // 3
        chip_y = 192
        for i, (ic_path, txt, col) in enumerate(chips):
            crect = pygame.Rect(rx + 18 + i * (chip_w + 8), chip_y, chip_w, 34)
            draw_glass_panel(
                surface, crect, (18, 23, 35, 230), (68, 80, 104, 185), radius=7, top_accent=False
            )
            ic = assets.get_scaled(ic_path, 16, 16)
            surface.blit(ic, (crect.x + 9, crect.y + 9))
            ts = f_mono.render(txt, True, col)
            surface.blit(ts, ts.get_rect(midleft=(crect.x + 30, crect.centery)))

        # Subtle section header above AI toggles
        div_y = 442
        lbl_ai = f_sec.render("AI CONTROLS", True, (158, 170, 192))
        surface.blit(lbl_ai, (rx + 20, div_y - 4))
        line_x0 = rx + 26 + lbl_ai.get_width()
        line_x1 = rx + self.card_rect.w - 20
        if line_x1 > line_x0:
            pygame.draw.line(surface, (62, 72, 92), (line_x0, div_y + 3), (line_x1, div_y + 3), 1)

        # Render buttons shifted cleanly with blade entrance slide
        for btn in self._buttons:
            if ox != 0:
                orig = btn.rect
                btn.rect = orig.move(ox, 0)
                try:
                    btn.render(surface, f_btn)
                finally:
                    btn.rect = orig
            else:
                btn.render(surface, f_btn)

        self.settings_modal.render(surface, assets)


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
        self._beat_anim_t: float = 1.0
        self._atmosphere = VaultAtmosphere(seed=101, particle_count=26)
        self._pip_rects: list[pygame.Rect] = []

        self.card_rect = pygame.Rect((VIEWPORT_W - 920) // 2, 434, 920, 210)
        btn_y = self.card_rect.bottom - 58
        self.prev_btn = Button(
            pygame.Rect(self.card_rect.right - 414, btn_y, 92, 38),
            "Prev",
            self._prev,
            style="glass",
            font_size=15,
            visible=False,
        )
        self.skip_btn = Button(
            pygame.Rect(self.card_rect.right - 308, btn_y, 130, 38),
            "Skip Intro",
            self._finish,
            style="glass",
            font_size=15,
        )
        self.next_btn = Button(
            pygame.Rect(self.card_rect.right - 164, btn_y, 136, 38),
            "Next",
            self._next,
            style="gold",
            font_size=15,
            focused=True,
        )
        self.show_beat(0)

    def show_beat(self, idx: int) -> None:
        self._beat_idx = clampi(idx, 0, len(self.BEATS) - 1)
        self._beat_anim_t = 0.0
        self.prev_btn.visible = self._beat_idx > 0
        if self._beat_idx >= len(self.BEATS) - 1:
            self.next_btn.text = "Return to Menu" if self.game_state.story_return_to_title else "Enter Vault!"
        else:
            self.next_btn.text = "Next"
        self.skip_btn.text = "Back" if self.game_state.story_return_to_title else "Skip Intro"

    def _prev(self) -> None:
        if self._beat_idx > 0:
            self.audio.play_sfx("button")
            self.show_beat(self._beat_idx - 1)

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
            if event.key in (pygame.K_LEFT, pygame.K_a):
                self._prev()
                return True
            if event.key in (
                pygame.K_SPACE,
                pygame.K_RETURN,
                pygame.K_KP_ENTER,
                pygame.K_RIGHT,
                pygame.K_d,
                pygame.K_w,
                pygame.K_UP,
            ):
                self._next()
                return True
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for idx, prect in enumerate(self._pip_rects):
                if prect.inflate(8, 12).collidepoint(mouse_pos):
                    if idx != self._beat_idx:
                        self.audio.play_sfx("button")
                        self.show_beat(idx)
                    return True
        if self.prev_btn.handle_event(event, mouse_pos):
            return True
        if self.skip_btn.handle_event(event, mouse_pos):
            return True
        if self.next_btn.handle_event(event, mouse_pos):
            return True
        return False

    def update(self, delta: float, mouse_pos: tuple[int, int]) -> None:
        self._bob_t += delta
        self._beat_anim_t = min(1.0, self._beat_anim_t + delta / 0.28)
        self._atmosphere.update(delta)
        self.prev_btn.update_hover(mouse_pos)
        self.skip_btn.update_hover(mouse_pos)
        self.next_btn.update_hover(mouse_pos)

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        beat = self.BEATS[self._beat_idx]
        accent: tuple[int, int, int] = beat["accent"]
        self._atmosphere.render(surface, assets, accent_rgb=accent, glow_center=(0.5, 0.34))

        cx = VIEWPORT_W // 2
        k = ease_out_cubic(self._beat_anim_t)
        lift = int(round((1.0 - k) * 14.0))

        f_title = assets.get_font("display", 44)
        f_spk = assets.get_font("display", 14)
        f_body = assets.get_font("body", 19)
        f_mono = assets.get_font("mono", 14)
        f_btn = assets.get_font("display", 15)

        # Eyebrow speaker flanked by delicate accent lines & diamonds
        spk_txt = str(beat["speaker"]).upper()
        spk_surf = f_spk.render(spk_txt, True, accent)
        spk_y = 66 + lift // 2
        spk_rect = spk_surf.get_rect(center=(cx, spk_y))
        surface.blit(spk_surf, spk_rect)
        for side in (-1, 1):
            x0 = spk_rect.left - 14 if side < 0 else spk_rect.right + 14
            x1 = x0 + side * 58
            pygame.draw.line(surface, accent, (x0, spk_y), (x1, spk_y), 1)
            dp = [(x0, spk_y - 3), (x0 + 3, spk_y), (x0, spk_y + 3), (x0 - 3, spk_y)]
            pygame.draw.polygon(surface, accent, dp)

        # Bold extruded metallic chapter title
        title_y = 114 + lift // 2
        draw_outlined_text(
            surface,
            str(beat["title"]),
            f_title,
            (255, 240, 198),
            (16, 18, 28),
            (cx, title_y),
            center=True,
            outline_px=3,
        )

        # Open character showcase stage (no enclosing box!)
        imgs: list[str] = beat["images"]
        stage_xs = [cx - 196, cx, cx + 196]
        stage_y = 290
        for i, path in enumerate(imgs):
            is_center = i == 1
            max_dim = 112.0 if is_center else 84.0
            raw = assets.get_image(path)
            rw, rh = raw.get_size()
            scale = min(max_dim / max(1, rw), max_dim / max(1, rh))
            sw = max(12, int(round(rw * scale)))
            sh = max(12, int(round(rh * scale)))
            sp = assets.get_scaled(path, sw, sh)

            # Soft radial halo behind sprite
            halo = make_radial_glow_rgb(78 if is_center else 56, accent, peak=0.40 if is_center else 0.25)
            surface.blit(
                halo,
                halo.get_rect(center=(stage_xs[i], stage_y - 12)),
                special_flags=pygame.BLEND_ADD,
            )

            # Asymmetric Disney follow-through bob + snug contact shadow
            phase = i * 1.15
            speed = 2.0 if is_center else 2.25
            amp = 6.0 if is_center else 4.2
            grounded = path in ("sprites/explorer.png", "sprites/vault_crest.png", "sprites/helper_npc.png")
            dy = math.sin(self._bob_t * speed + phase) * (2.0 if grounded else amp)
            shadow = self._atmosphere.get_shadow_ellipse(int(sw * 0.85), 16 if is_center else 12)
            if grounded:
                base_y = stage_y + 52
                surface.blit(shadow, shadow.get_rect(center=(stage_xs[i], base_y + 2)))
                surface.blit(sp, sp.get_rect(midbottom=(stage_xs[i], int(round(base_y + dy + lift)))))
            else:
                surface.blit(shadow, shadow.get_rect(center=(stage_xs[i], stage_y + sh // 2 + 16)))
                cy_s = int(round(stage_y + dy + lift))
                surface.blit(sp, sp.get_rect(center=(stage_xs[i], cy_s)))

        # Lower cinematic dialogue ribbon with colored left accent bar
        draw_glass_panel(surface, self.card_rect, (14, 18, 28, 238), PANEL_BORDER, radius=12)
        bar = pygame.Rect(self.card_rect.x + 14, self.card_rect.y + 22, 4, self.card_rect.h - 92)
        pygame.draw.rect(surface, accent, bar, border_radius=2)

        body_txt = str(beat["body"])
        if self._beat_idx == 2:
            dash_key = self.game_state.key_bindings["dash"]
            dash_hint = "Shift / K / X" if dash_key == pygame.K_LSHIFT else format_key_name(dash_key)
            body_txt = body_txt.replace("Shift / K / X", dash_hint)
        by = self.card_rect.y + 30
        for line in wrap_text(body_txt, f_body, self.card_rect.w - 72):
            surface.blit(f_body.render(line, True, (242, 238, 224)), (self.card_rect.x + 34, by))
            by += 30

        # Subtle divider above bottom controls
        div_y = self.card_rect.bottom - 72
        pygame.draw.line(
            surface, (52, 62, 82), (self.card_rect.x + 28, div_y), (self.card_rect.right - 28, div_y), 1
        )

        # Interactive 4-pip chapter dots + mono counter
        self._pip_rects.clear()
        px = self.card_rect.x + 32
        py = self.card_rect.bottom - 39
        for i in range(len(self.BEATS)):
            active = i == self._beat_idx
            pw = 26 if active else 10
            prect = pygame.Rect(px, py - 5, pw, 10)
            self._pip_rects.append(prect)
            pygame.draw.rect(surface, accent if active else (76, 86, 108), prect, border_radius=5)
            px += pw + 8
        prog = f"{self._beat_idx + 1:02d} / {len(self.BEATS):02d}"
        prog_s = f_mono.render(prog, True, (186, 196, 214))
        surface.blit(prog_s, prog_s.get_rect(midleft=(px + 10, py)))

        self.prev_btn.render(surface, f_btn)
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
        self._atmosphere = VaultAtmosphere(seed=303, particle_count=32)

        self.card_rect = pygame.Rect((VIEWPORT_W - 1020) // 2, 136, 1020, 514)
        by = self.card_rect.bottom - 20
        self.again_btn = Button(
            pygame.Rect(VIEWPORT_W // 2 - 296, by, 184, 44),
            "Play Again",
            self._click_again,
            style="gold",
            font_size=16,
        )
        self.levels_btn = Button(
            pygame.Rect(VIEWPORT_W // 2 - 92, by, 184, 44),
            "Stages",
            self._open_levels,
            style="glass",
            font_size=15,
        )
        self.menu_btn = Button(
            pygame.Rect(VIEWPORT_W // 2 + 112, by, 184, 44),
            "Main Menu",
            self._click_menu,
            style="glass",
            font_size=15,
        )
        self._buttons = [self.again_btn, self.levels_btn, self.menu_btn]
        self._focus_idx: int = 0
        self._sync_focus()

    def _sync_focus(self) -> None:
        self._focus_idx = clampi(self._focus_idx, 0, len(self._buttons) - 1)
        for idx, btn in enumerate(self._buttons):
            btn.focused = idx == self._focus_idx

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
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_LEFT, pygame.K_a):
                self._focus_idx = (self._focus_idx - 1) % len(self._buttons)
                self._sync_focus()
                return True
            if event.key in (pygame.K_RIGHT, pygame.K_d):
                self._focus_idx = (self._focus_idx + 1) % len(self._buttons)
                self._sync_focus()
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                btn = self._buttons[self._focus_idx]
                if not btn.disabled and btn.on_click is not None:
                    btn.on_click()
                return True
        if event.type == pygame.MOUSEMOTION:
            for idx, btn in enumerate(self._buttons):
                if btn.rect.collidepoint(mouse_pos):
                    self._focus_idx = idx
                    self._sync_focus()
                    break
        for btn in self._buttons:
            if btn.handle_event(event, mouse_pos):
                return True
        return False

    def start_stats_animation(self) -> None:
        self._stats_anim_t = 0.0
        self._focus_idx = 0
        self._sync_focus()

    def update(self, mouse_pos: tuple[int, int], delta: float = 0.0) -> None:
        self._stats_anim_t += delta
        self._atmosphere.update(delta)
        if self.level_select.visible:
            self.level_select.update(mouse_pos)
            return
        for btn in self._buttons:
            btn.update_hover(mouse_pos)
        self._sync_focus()

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        self._atmosphere.render(surface, assets, accent_rgb=(108, 224, 174), glow_center=(0.30, 0.44))

        cx = VIEWPORT_W // 2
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

        f_title = assets.get_font("display", 46)
        f_rank = assets.get_font("display", 18)
        f_kpi_lbl = assets.get_font("display", 11)
        f_kpi_val = assets.get_font("display", 22)
        f_body = assets.get_font("body", 15)
        f_small = assets.get_font("body", 13)

        # Top celebration header
        draw_outlined_text(
            surface,
            "VAULT CONQUERED!",
            f_title,
            (255, 224, 98),
            (14, 18, 28),
            (cx, 54),
            center=True,
            outline_px=3,
        )
        r_surf = f_rank.render(f"Rank: {rank}", True, EMERALD_ACCENT)
        r_pill = pygame.Rect(cx - r_surf.get_width() // 2 - 22, 92, r_surf.get_width() + 44, 34)
        draw_glass_panel(
            surface, r_pill, (16, 30, 32, 232), (107, 230, 184, 210), radius=16, top_accent=False
        )
        surface.blit(r_surf, r_surf.get_rect(center=r_pill.center))

        # Left Hero Diorama (grounded stone plinth + Vault Crest + Explorer + 3 arguing agents)
        plinth_cx = self.card_rect.x + 200
        plinth_y = 486
        plinth = pygame.Rect(self.card_rect.x + 28, plinth_y, 344, 24)
        draw_glass_panel(surface, plinth, (34, 40, 56, 245), (218, 178, 78, 215), radius=4, top_accent=True)

        crest_glow = make_radial_glow_rgb(160, (250, 206, 86), peak=0.45)
        surface.blit(
            crest_glow,
            crest_glow.get_rect(center=(plinth_cx + 48, plinth_y - 98)),
            special_flags=pygame.BLEND_ADD,
        )
        crest = assets.get_scaled("sprites/vault_crest.png", 174, 176)
        c_sh = self._atmosphere.get_shadow_ellipse(162, 16)
        surface.blit(c_sh, c_sh.get_rect(center=(plinth_cx + 52, plinth_y + 2)))
        surface.blit(crest, crest.get_rect(midbottom=(plinth_cx + 52, plinth_y + 4)))

        exp_x = plinth_cx - 88
        exp_sh = self._atmosphere.get_shadow_ellipse(56, 12)
        surface.blit(exp_sh, exp_sh.get_rect(center=(exp_x, plinth_y + 2)))
        exp_sp = assets.get_scaled("sprites/explorer.png", 72, 158)
        exp_bob = int(round(math.sin(self._stats_anim_t * 2.4) * 3.0))
        surface.blit(exp_sp, exp_sp.get_rect(midbottom=(exp_x, plinth_y + 2 + exp_bob)))

        agent_specs = [
            ("sprites/agent_spike.png", 66, 48, plinth_cx - 72, plinth_y - 238, 0.0),
            ("sprites/agent_wall.png", 66, 44, plinth_cx + 32, plinth_y - 258, 1.4),
            ("sprites/agent_hole.png", 66, 42, plinth_cx + 124, plinth_y - 216, 2.7),
        ]
        for path, aw, ah, ax, ay, ph in agent_specs:
            ady = int(round(math.sin(self._stats_anim_t * 2.8 + ph) * 6.0))
            asp = assets.get_scaled(path, aw, ah)
            surface.blit(asp, asp.get_rect(center=(ax, ay + ady)))

        # Right Run Summary & Epilogue column
        rx = self.card_rect.x + 422
        rw = self.card_rect.right - rx - 16
        progress = _result_progress(self._stats_anim_t)
        shown_deaths = _count_down_result(self.game_state.deaths, progress, 5)
        shown_time = self.game_state.elapsed_time + math.ceil(18 * (1.0 - progress))
        shown_total_gears = _count_up_result(total_gears, progress)

        kpis = [
            ("sprites/icon_skull.png", "TOTAL DEATHS", str(shown_deaths), (244, 132, 122)),
            ("sprites/icon_timer.png", "TOTAL TIME", self.game_state.format_time(shown_time), TEXT_LIGHT),
            (
                "sprites/golden_gear.png",
                "GEARS BANKED",
                f"{shown_total_gears} / {TOTAL_GEARS}",
                (252, 218, 86),
            ),
        ]
        kgap = 12
        kw = (rw - kgap * 2) // 3
        ky = 166
        for i, (ic_p, lbl, val, vcol) in enumerate(kpis):
            krect = pygame.Rect(rx + i * (kw + kgap), ky, kw, 84)
            draw_glass_panel(
                surface, krect, (18, 23, 35, 235), (72, 86, 112, 215), radius=10, top_accent=True
            )
            ic = assets.get_scaled(ic_p, 18, 18)
            surface.blit(ic, (krect.x + 12, krect.y + 12))
            ls = f_kpi_lbl.render(lbl, True, TEXT_MUTED)
            surface.blit(ls, (krect.x + 36, krect.y + 15))
            vs = f_kpi_val.render(val, True, vcol)
            surface.blit(vs, vs.get_rect(center=(krect.centerx, krect.y + 56)))

        # Stage 6 summary card with 3 distinct metallic medal slots
        st_rect = pygame.Rect(rx, 266, rw, 116)
        draw_glass_panel(surface, st_rect, (16, 21, 33, 232), (82, 96, 124, 210), radius=10, top_accent=False)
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
        surface.blit(f_body.render(stage_summary, True, TEXT_LIGHT), (st_rect.x + 18, st_rect.y + 18))

        if self.game_state.last_level_new_record:
            record = "NEW RECORD!"
            record_color = (108, 235, 178)
        else:
            raw_rt = float(stage_stats.get("bestTime", -1.0))
            record_time = self.game_state.format_time(raw_rt) if raw_rt >= 0.0 else "--:--"
            raw_rg = int(stage_stats.get("bestGears", -1))
            record_gears = f"{raw_rg}/{GEARS_PER_LEVEL}" if raw_rg >= 0 else f"--/{GEARS_PER_LEVEL}"
            raw_rd = int(stage_stats.get("bestDeaths", -1))
            record_deaths = str(raw_rd) if raw_rd >= 0 else "--"
            record = f"Best Stage: {record_gears} Gears   |   {record_time}   |   {record_deaths} Deaths"
            record_color = TEXT_MUTED
        surface.blit(f_small.render(record, True, record_color), (st_rect.x + 18, st_rect.y + 48))

        award_gears = set(self.game_state.last_level_rating_gears)
        _draw_rating_medal_slots(
            surface,
            assets,
            (st_rect.x + 92, st_rect.bottom - 24),
            award_gears,
            size=26,
            spacing=44,
            anim_t=self._stats_anim_t,
            show_labels=False,
        )

        # Styled Epilogue plaque with violet-gold accent bar
        ep_rect = pygame.Rect(rx, 400, rw, 138)
        draw_glass_panel(
            surface, ep_rect, (22, 24, 38, 232), (186, 118, 236, 195), radius=10, top_accent=False
        )
        pygame.draw.rect(
            surface,
            (214, 118, 245),
            pygame.Rect(ep_rect.x + 12, ep_rect.y + 18, 4, ep_rect.h - 36),
            border_radius=2,
        )
        if total_gears >= TOTAL_GEARS:
            ep_txt = (
                f"Epilogue: All {TOTAL_GEARS} Golden Gears secured! Even inverted gravity couldn't stop our "
                "yellow-coated explorer—leaving Spike, Wall, and Hole Agents arguing over who "
                "forgot to lock the ceiling!"
            )
        else:
            ep_txt = (
                "Epilogue: Out through the Vault Core portal! Spike blames Wall, Wall blames Hole, "
                "and Hole insists the floor WAS there a second ago. "
                f"({total_gears}/{TOTAL_GEARS} Gears found—replay stages to collect them all!)"
            )
        ey = ep_rect.y + 20
        for line in wrap_text(ep_txt, f_body, ep_rect.w - 48):
            surface.blit(f_body.render(line, True, TEXT_LIGHT), (ep_rect.x + 28, ey))
            ey += 26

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
        self.card_rect = pygame.Rect((VIEWPORT_W - 960) // 2, 152, 960, 492)
        self._stats_anim_t = 0.0
        self._atmosphere = VaultAtmosphere(seed=202, particle_count=28)
        btn_y = self.card_rect.bottom - 18
        self.next_btn = Button(
            pygame.Rect(VIEWPORT_W // 2 - 320, btn_y, 198, 44),
            "Next Stage",
            self._next_stage,
            style="gold",
            font_size=16,
        )
        self.replay_btn = Button(
            pygame.Rect(VIEWPORT_W // 2 - 99, btn_y, 198, 44),
            "Replay Stage",
            self._replay_stage,
            style="glass",
            font_size=16,
        )
        self.menu_btn = Button(
            pygame.Rect(VIEWPORT_W // 2 + 122, btn_y, 198, 44),
            "Main Menu",
            self._main_menu,
            style="glass",
            font_size=16,
        )
        self._buttons = [self.next_btn, self.replay_btn, self.menu_btn]
        self._focus_idx: int = 0
        self._sync_focus()

    def _sync_focus(self) -> None:
        self._focus_idx = clampi(self._focus_idx, 0, len(self._buttons) - 1)
        for idx, btn in enumerate(self._buttons):
            btn.focused = idx == self._focus_idx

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
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_LEFT, pygame.K_a):
                self._focus_idx = (self._focus_idx - 1) % len(self._buttons)
                self._sync_focus()
                return True
            if event.key in (pygame.K_RIGHT, pygame.K_d):
                self._focus_idx = (self._focus_idx + 1) % len(self._buttons)
                self._sync_focus()
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                btn = self._buttons[self._focus_idx]
                if not btn.disabled and btn.on_click is not None:
                    btn.on_click()
                return True
        if event.type == pygame.MOUSEMOTION:
            for idx, btn in enumerate(self._buttons):
                if btn.rect.collidepoint(mouse_pos):
                    self._focus_idx = idx
                    self._sync_focus()
                    break
        for btn in self._buttons:
            if btn.handle_event(event, mouse_pos):
                return True
        return False

    def start_stats_animation(self) -> None:
        self._stats_anim_t = 0.0
        self._focus_idx = 0
        self._sync_focus()

    def update(self, mouse_pos: tuple[int, int], delta: float = 0.0) -> None:
        self._stats_anim_t += delta
        self._atmosphere.update(delta)
        for btn in self._buttons:
            btn.update_hover(mouse_pos)
        self._sync_focus()

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        self._atmosphere.render(surface, assets, accent_rgb=(248, 202, 82), glow_center=(0.31, 0.42))

        level = self.game_state.current_level
        info = self.game_state.get_level_info(level)
        f_title = assets.get_font("display", 44)
        f_stage = assets.get_font("display", 19)
        f_body = assets.get_font("body", 15)
        f_kpi_lbl = assets.get_font("display", 11)
        f_kpi_val = assets.get_font("display", 24)

        cx = VIEWPORT_W // 2
        draw_outlined_text(
            surface,
            "STAGE CLEARED!",
            f_title,
            GOLD_ACCENT,
            (13, 18, 25),
            (cx, 56),
            center=True,
            outline_px=3,
        )
        stage = f"Stage {level}: {info.get('name', '')}"
        stage_surf = f_stage.render(stage, True, TEXT_LIGHT)
        surface.blit(stage_surf, stage_surf.get_rect(center=(cx, 102)))

        if self.game_state.last_level_new_record:
            rec_s = assets.get_font("display", 13).render("NEW RECORD!", True, (108, 235, 178))
            r_pill = pygame.Rect(cx - rec_s.get_width() // 2 - 16, 124, rec_s.get_width() + 32, 24)
            draw_glass_panel(
                surface, r_pill, (16, 34, 30, 235), (108, 235, 178, 220), radius=12, top_accent=False
            )
            surface.blit(rec_s, rec_s.get_rect(center=r_pill.center))

        # Left column: Explorer showcase + 3 Bronze/Silver/Gold medal slots
        left_cx = self.card_rect.x + 195
        exp_halo = make_radial_glow_rgb(130, (250, 206, 86), peak=0.38)
        surface.blit(exp_halo, exp_halo.get_rect(center=(left_cx, 286)), special_flags=pygame.BLEND_ADD)
        exp_sh = self._atmosphere.get_shadow_ellipse(64, 14)
        surface.blit(exp_sh, exp_sh.get_rect(center=(left_cx, 386)))
        exp_sp = assets.get_scaled("sprites/explorer.png", 80, 176)
        exp_bob = int(round(math.sin(self._stats_anim_t * 2.5) * 3.5))
        surface.blit(exp_sp, exp_sp.get_rect(midbottom=(left_cx, 388 + exp_bob)))

        award_gears = set(self.game_state.last_level_rating_gears)
        _draw_rating_medal_slots(
            surface,
            assets,
            (left_cx, 480),
            award_gears,
            size=60,
            spacing=114,
            anim_t=self._stats_anim_t,
            show_labels=True,
        )

        # Right column: 3 beveled KPI cards + Stage Objectives panel
        rx = self.card_rect.x + 416
        rw = self.card_rect.right - rx - 16
        progress = _result_progress(self._stats_anim_t)
        shown_time = self.game_state.level_elapsed_time + math.ceil(18 * (1.0 - progress))
        shown_gears = _count_up_result(self.game_state.last_level_gear_count, progress)
        shown_deaths = _count_down_result(self.game_state.level_deaths, progress, 5)

        kpis = [
            ("sprites/icon_timer.png", "TIME", self.game_state.format_time(shown_time), TEXT_LIGHT),
            ("sprites/golden_gear.png", "GEARS", f"{shown_gears} / {GEARS_PER_LEVEL}", GOLD_ACCENT),
            ("sprites/icon_skull.png", "DEATHS", str(shown_deaths), (244, 132, 122)),
        ]
        kgap = 14
        kw = (rw - kgap * 2) // 3
        ky = 200
        for i, (ic_p, lbl, val, vcol) in enumerate(kpis):
            krect = pygame.Rect(rx + i * (kw + kgap), ky, kw, 108)
            draw_glass_panel(
                surface, krect, (18, 23, 35, 235), (78, 92, 118, 215), radius=10, top_accent=True
            )
            ic = assets.get_scaled(ic_p, 20, 20)
            surface.blit(ic, (krect.x + 14, krect.y + 14))
            surface.blit(f_kpi_lbl.render(lbl, True, TEXT_MUTED), (krect.x + 40, krect.y + 18))
            vs = f_kpi_val.render(val, True, vcol)
            surface.blit(vs, vs.get_rect(center=(krect.centerx, krect.y + 70)))

        max_deaths, max_time = LEVEL_GEAR_THRESHOLDS[level - 1]
        objective_rect = pygame.Rect(rx, 332, rw, 208)
        draw_glass_panel(
            surface, objective_rect, (16, 21, 33, 235), (214, 173, 76, 175), radius=10, top_accent=True
        )
        hdr_s = assets.get_font("display", 12).render("STAGE MEDAL OBJECTIVES", True, GOLD_ACCENT)
        surface.blit(hdr_s, (objective_rect.x + 22, objective_rect.y + 20))
        pygame.draw.line(
            surface,
            (54, 64, 84),
            (objective_rect.x + 22, objective_rect.y + 44),
            (objective_rect.right - 22, objective_rect.y + 44),
            1,
        )

        objectives = [
            ("bronze", True, "Clear the level"),
            ("silver", "silver" in award_gears, "Collect all 3 level gears"),
            (
                "gold",
                "gold" in award_gears,
                f"Finish within {self.game_state.format_time(max_time)} with "
                f"{max_deaths} {'death' if max_deaths == 1 else 'deaths'} or fewer",
            ),
        ]
        for i, (tier, completed, description) in enumerate(objectives):
            color = (103, 226, 151) if completed else (238, 105, 105)
            row_y = objective_rect.y + 62 + i * 44
            _draw_rating_gear(surface, assets, (objective_rect.x + 34, row_y + 11), tier, completed, size=20)
            desc_surf = f_body.render(description, True, TEXT_LIGHT if completed else (178, 184, 198))
            surface.blit(desc_surf, (objective_rect.x + 56, row_y + 1))
            mark_x = objective_rect.right - 32
            if completed:
                pygame.draw.line(surface, color, (mark_x - 8, row_y + 11), (mark_x - 2, row_y + 17), 3)
                pygame.draw.line(surface, color, (mark_x - 2, row_y + 17), (mark_x + 9, row_y + 4), 3)
            else:
                pygame.draw.line(surface, color, (mark_x - 7, row_y + 5), (mark_x + 7, row_y + 19), 3)
                pygame.draw.line(surface, color, (mark_x + 7, row_y + 5), (mark_x - 7, row_y + 19), 3)

        self.next_btn.render(surface, assets.get_font("display", 16))
        self.replay_btn.render(surface, assets.get_font("display", 16))
        self.menu_btn.render(surface, assets.get_font("display", 16))
