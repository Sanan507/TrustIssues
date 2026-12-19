"""Cinematic full-bleed Title Screen inspired by Hollow Knight, Hades, and Dead Cells."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING, Callable

import pygame

from ..config import GEARS_PER_LEVEL, NUM_LEVELS, VIEWPORT_H, VIEWPORT_W
from ..math_utils import clamp, lerpf
from .screens import LevelSelectModal, SettingsModal
from .widgets import Button, _get_vertical_gradient, draw_glass_panel

if TYPE_CHECKING:
    from ..assets import AssetManager
    from ..audio import AudioManager
    from ..game_state import GameState


def _ease_out_cubic(t: float) -> float:
    u = 1.0 - clamp(t, 0.0, 1.0)
    return 1.0 - u * u * u


def _ease_in_out_quad(t: float) -> float:
    x = clamp(t, 0.0, 1.0)
    if x < 0.5:
        return 2.0 * x * x
    return 1.0 - ((-2.0 * x + 2.0) ** 2) / 2.0


def _lerp_rgb(
    a: tuple[int, int, int], b: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    u = clamp(t, 0.0, 1.0)
    return (
        int(round(lerpf(float(a[0]), float(b[0]), u))),
        int(round(lerpf(float(a[1]), float(b[1]), u))),
        int(round(lerpf(float(a[2]), float(b[2]), u))),
    )


def _render_tracked_text(
    font: pygame.font.Font,
    text: str,
    color: tuple[int, int, int],
    tracking: int = 3,
) -> pygame.Surface:
    """Render uppercase/tracked text with extra horizontal spacing between characters."""
    if not text:
        return pygame.Surface((1, 1), pygame.SRCALPHA)
    glyphs = [font.render(ch, True, color) for ch in text]
    total_w = sum(g.get_width() for g in glyphs) + tracking * max(0, len(glyphs) - 1)
    max_h = max(g.get_height() for g in glyphs)
    out = pygame.Surface((max(1, total_w), max(1, max_h)), pygame.SRCALPHA)
    x = 0
    for g in glyphs:
        out.blit(g, (x, 0))
        x += g.get_width() + tracking
    return out


def _make_radial_glow_rgb(
    radius: int, color: tuple[int, int, int], peak: float = 1.0
) -> pygame.Surface:
    """Build an RGB radial falloff surface suitable for additive blending."""
    size = max(2, radius * 2)
    low_n = min(64, max(16, size // 2))
    low = pygame.Surface((low_n, low_n))
    half = low_n * 0.5
    inv_r = 1.0 / max(1.0, half)
    for yy in range(low_n):
        dy = (yy + 0.5 - half) * inv_r
        for xx in range(low_n):
            dx = (xx + 0.5 - half) * inv_r
            d = math.sqrt(dx * dx + dy * dy)
            if d >= 1.0:
                continue
            f = (1.0 - d) ** 2.2 * peak
            low.set_at(
                (xx, yy),
                (
                    min(255, int(color[0] * f)),
                    min(255, int(color[1] * f)),
                    min(255, int(color[2] * f)),
                ),
            )
    return pygame.transform.smoothscale(low, (size, size))


class TitleScreen:
    """Full-bleed cinematic main menu with keyboard & mouse navigation."""

    _BG_W = 1376
    _BG_H = 774
    _LOGO_X = 92
    _MENU_X = 104
    _MENU_HIT_X = 80
    _MENU_HIT_W = 380
    _MENU_HIT_H = 44
    _MENU_FIRST_CY = 382
    _MENU_SPACING = 45
    _MENU_PRIMARY_EXTRA = 20

    _CREST_CX = 1028
    _CREST_CY = 450
    _EXPLORER_X = 852
    _LEDGE_Y = 562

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

        self._t: float = 0.0
        self._intro_t: float = 0.0
        self._selected: int = 0
        self._pressed_idx: int | None = None
        self._item_anim: list[float] = []
        self._items: list[tuple[str, Callable[[], None], str]] = []
        self._continue_stage: int = 1
        self._has_save: bool = False

        self._mouse: tuple[int, int] = (VIEWPORT_W // 2, VIEWPORT_H // 2)
        self._parallax_x: float = 0.0
        self._parallax_y: float = 0.0

        self._rng = random.Random()
        self._particles: list[dict[str, float | bool]] = []
        for _ in range(52):
            self._particles.append(
                {
                    "x": self._rng.uniform(0.0, float(VIEWPORT_W)),
                    "y": self._rng.uniform(0.0, float(VIEWPORT_H)),
                    "vy": self._rng.uniform(-24.0, -7.0),
                    "vx": self._rng.uniform(-5.5, 5.5),
                    "r": float(self._rng.randint(1, 2)),
                    "phase": self._rng.uniform(0.0, math.tau),
                    "warm": self._rng.random() >= 0.25,
                }
            )

        self.level_select = LevelSelectModal(game_state, audio, on_select_level)
        self.settings_modal = SettingsModal(
            game_state,
            audio,
            allow_reset=False,
            on_toggle_fullscreen=on_toggle_fullscreen,
            get_fullscreen=get_fullscreen,
        )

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

        # Lazily built caches (zero per-pixel loops during rendering)
        self._bg_cache: pygame.Surface | None = None
        self._grade_cache: pygame.Surface | None = None
        self._amber_glow_cache: pygame.Surface | None = None
        self._shafts_cache: list[pygame.Surface] | None = None
        self._glow_dot_cache: dict[tuple[int, bool], pygame.Surface] = {}
        self._agent_glow_cache: dict[tuple[int, int, int], pygame.Surface] = {}
        self._logo_cache: pygame.Surface | None = None
        self._logo_mask_cache: pygame.Surface | None = None
        self._crest_glow_cache: pygame.Surface | None = None
        self._ledge_cache: pygame.Surface | None = None
        self._highlight_bar_cache: pygame.Surface | None = None
        self._highlight_bar_danger_cache: pygame.Surface | None = None
        self._shadow_cache: dict[tuple[int, int], pygame.Surface] = {}
        self._fade_overlay: pygame.Surface | None = None
        self._glint_surf: pygame.Surface | None = None

        self.refresh()

    # ------------------------------------------------------------------
    # Public menu helpers & contract
    # ------------------------------------------------------------------
    def menu_labels(self) -> list[str]:
        return [label for label, _, _ in self._items]

    def item_rect(self, idx: int) -> pygame.Rect:
        cy = self._item_center_y(idx)
        return pygame.Rect(
            self._MENU_HIT_X, cy - self._MENU_HIT_H // 2, self._MENU_HIT_W, self._MENU_HIT_H
        )

    def _item_center_y(self, idx: int) -> int:
        y = self._MENU_FIRST_CY
        for i in range(idx):
            y += self._MENU_SPACING
            if i < len(self._items) and self._items[i][2] == "primary":
                y += self._MENU_PRIMARY_EXTRA
        return y

    def refresh(self) -> None:
        show_continue = self.game_state.has_saved_run or self.game_state.unlocked_level > 1
        self._has_save = show_continue
        self._continue_stage = (
            self.game_state.saved_level
            if self.game_state.has_saved_run
            else self.game_state.unlocked_level
        )
        items: list[tuple[str, Callable[[], None], str]] = []
        if show_continue:
            items.append(("CONTINUE", self._click_continue, "primary"))
            items.append(("NEW GAME", self._click_play, "normal"))
        else:
            items.append(("PLAY", self._click_play, "primary"))
        items.extend(
            [
                ("STAGE SELECT", self._open_levels, "normal"),
                ("STORY", self._click_story, "normal"),
                ("SETTINGS", self._open_settings, "normal"),
                ("QUIT", self._click_exit, "danger"),
            ]
        )
        self._items = items
        if self._selected >= len(self._items):
            self._selected = max(0, len(self._items) - 1)
        if len(self._item_anim) != len(self._items):
            self._item_anim = [1.0 if i == self._selected else 0.0 for i in range(len(self._items))]
        self.settings_modal.refresh()

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def _play_hover_tick(self) -> None:
        self.audio.play_sfx("button", 0.05, -14.0)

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

    def _move(self, delta_idx: int) -> None:
        if not self._items:
            return
        nxt = (self._selected + delta_idx) % len(self._items)
        if nxt != self._selected:
            self._selected = nxt
            self._play_hover_tick()

    def _activate(self, idx: int) -> None:
        if self._intro_t < 0.5 or not (0 <= idx < len(self._items)):
            return
        _, callback, _ = self._items[idx]
        callback()

    # ------------------------------------------------------------------
    # Input & simulation update
    # ------------------------------------------------------------------
    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if self.level_select.visible:
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_p):
                self.level_select.visible = False
                return True
            return self.level_select.handle_event(event, mouse_pos)
        if self.settings_modal.is_open:
            return self.settings_modal.handle_event(event, mouse_pos)

        self._mouse = mouse_pos

        for btn in (self.fullscreen_btn, self.settings_btn):
            if btn.handle_event(event, mouse_pos):
                return True

        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_UP, pygame.K_w):
                self._move(-1)
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s):
                self._move(1)
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self._activate(self._selected)
                return True
            return False

        if event.type == pygame.MOUSEMOTION:
            for i in range(len(self._items)):
                if self.item_rect(i).collidepoint(mouse_pos):
                    if self._selected != i:
                        self._selected = i
                        self._play_hover_tick()
                    return False
            return False

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            for i in range(len(self._items)):
                if self.item_rect(i).collidepoint(mouse_pos):
                    self._selected = i
                    self._pressed_idx = i
                    return True
            return False

        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            pressed = self._pressed_idx
            self._pressed_idx = None
            if pressed is not None and 0 <= pressed < len(self._items):
                if self.item_rect(pressed).collidepoint(mouse_pos):
                    self._activate(pressed)
                    return True
            return False

        return False

    def update(self, delta: float, mouse_pos: tuple[int, int]) -> None:
        self._t += delta
        self._intro_t += delta
        self._mouse = mouse_pos

        if self.level_select.visible:
            self.level_select.update(mouse_pos)
            return
        if self.settings_modal.is_open:
            self.settings_modal.update(delta, mouse_pos)
            return

        # Smooth parallax easing toward mouse cursor
        tx = clamp((mouse_pos[0] - VIEWPORT_W * 0.5) / (VIEWPORT_W * 0.5), -1.0, 1.0)
        ty = clamp((mouse_pos[1] - VIEWPORT_H * 0.5) / (VIEWPORT_H * 0.5), -1.0, 1.0)
        p_rate = min(1.0, delta * 3.0)
        self._parallax_x = lerpf(self._parallax_x, tx, p_rate)
        self._parallax_y = lerpf(self._parallax_y, ty, p_rate)

        # Ease per-item selection highlight
        a_rate = min(1.0, delta * 10.0)
        for i in range(len(self._item_anim)):
            target = 1.0 if i == self._selected else 0.0
            self._item_anim[i] = lerpf(self._item_anim[i], target, a_rate)

        # Drift dust/ember particles upward
        for p in self._particles:
            p["x"] = float(p["x"]) + float(p["vx"]) * delta
            p["y"] = float(p["y"]) + float(p["vy"]) * delta
            if float(p["y"]) < -20.0:
                p["y"] = float(VIEWPORT_H) + 18.0
                p["x"] = self._rng.uniform(0.0, float(VIEWPORT_W))
            if float(p["x"]) < -20.0:
                p["x"] = float(VIEWPORT_W) + 16.0
            elif float(p["x"]) > float(VIEWPORT_W) + 20.0:
                p["x"] = -16.0

        for btn in (self.fullscreen_btn, self.settings_btn):
            btn.update_hover(mouse_pos)

    # ------------------------------------------------------------------
    # Lazy surface cache builders
    # ------------------------------------------------------------------
    def _ensure_bg_and_grade(self, assets: AssetManager) -> None:
        if self._bg_cache is None:
            self._bg_cache = assets.get_scaled("backgrounds/arena_bg.png", self._BG_W, self._BG_H)

        if self._grade_cache is None or self._amber_glow_cache is None:
            gw, gh = 160, 90
            dark_low = pygame.Surface((gw, gh), pygame.SRCALPHA)
            glow_low = pygame.Surface((gw, gh))
            for yy in range(gh):
                ny = (yy + 0.5) / gh
                for xx in range(gw):
                    nx = (xx + 0.5) / gw
                    # Left-side dark reading wash fading smoothly toward the hero scene
                    left_t = clamp((0.58 - nx) / 0.44, 0.0, 1.0)
                    left_a = lerpf(62.0, 208.0, left_t * left_t * (3.0 - 2.0 * left_t))
                    # Elliptical vignette darkening corners
                    ex = (nx - 0.52) / 0.58
                    ey = (ny - 0.48) / 0.62
                    ed = math.sqrt(ex * ex + ey * ey)
                    vig_t = clamp((ed - 0.34) / 0.72, 0.0, 1.0)
                    vig_a = vig_t * vig_t * 172.0
                    # Gentle bottom floor darkening for footer legibility
                    bot_t = clamp((ny - 0.78) / 0.22, 0.0, 1.0)
                    bot_a = bot_t * bot_t * 110.0
                    alpha = min(232, int(max(left_a, vig_a) + bot_a * 0.45))
                    dark_low.set_at((xx, yy), (8, 12, 22, alpha))

                    # Warm amber atmospheric glow centred behind the Vault Crest
                    ax = (nx - 0.76) / 0.32
                    ay = (ny - 0.42) / 0.36
                    ad = max(0.0, 1.0 - (ax * ax + ay * ay))
                    gf = ad * ad * 0.24
                    if gf > 0.0:
                        glow_low.set_at(
                            (xx, yy),
                            (int(255 * gf), int(190 * gf), int(90 * gf)),
                        )
            self._grade_cache = pygame.transform.smoothscale(dark_low, (VIEWPORT_W, VIEWPORT_H))
            self._amber_glow_cache = pygame.transform.smoothscale(glow_low, (VIEWPORT_W, VIEWPORT_H))

    def _ensure_shafts(self) -> list[pygame.Surface]:
        if self._shafts_cache is not None:
            return self._shafts_cache
        lw, lh = 160, 90
        specs = [
            [(108, -4), (126, -4), (82, 94), (58, 94)],
            [(134, -4), (158, -4), (114, 94), (86, 94)],
            [(86, -4), (98, -4), (52, 94), (36, 94)],
        ]
        shafts: list[pygame.Surface] = []
        for poly in specs:
            low = pygame.Surface((lw, lh), pygame.SRCALPHA)
            pygame.draw.polygon(low, (255, 226, 160, 95), poly)
            # Soft edge attenuation along beam length
            fade = pygame.Surface((lw, lh), pygame.SRCALPHA)
            for yy in range(lh):
                t = yy / max(1, lh - 1)
                a = int(lerpf(255.0, 42.0, t))
                pygame.draw.line(fade, (255, 255, 255, a), (0, yy), (lw, yy))
            low.blit(fade, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            shafts.append(pygame.transform.smoothscale(low, (VIEWPORT_W, VIEWPORT_H)))
        self._shafts_cache = shafts
        return shafts

    def _get_glow_dot(self, radius: int, warm: bool) -> pygame.Surface:
        key = (radius, warm)
        cached = self._glow_dot_cache.get(key)
        if cached is not None:
            return cached
        col = (255, 200, 110) if warm else (150, 210, 255)
        dot = _make_radial_glow_rgb(max(4, radius * 4), col, peak=0.9)
        self._glow_dot_cache[key] = dot
        return dot

    def _get_agent_glow(self, color: tuple[int, int, int]) -> pygame.Surface:
        cached = self._agent_glow_cache.get(color)
        if cached is not None:
            return cached
        surf = _make_radial_glow_rgb(38, color, peak=0.58)
        self._agent_glow_cache[color] = surf
        return surf

    def _get_shadow_ellipse(self, w: int, h: int) -> pygame.Surface:
        key = (w, h)
        cached = self._shadow_cache.get(key)
        if cached is not None:
            return cached
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.ellipse(s, (5, 7, 14, 145), s.get_rect())
        self._shadow_cache[key] = s
        return s

    def _ensure_highlight_bars(self) -> tuple[pygame.Surface, pygame.Surface]:
        if self._highlight_bar_cache is None or self._highlight_bar_danger_cache is None:
            w, h = self._MENU_HIT_W, self._MENU_HIT_H
            for danger in (False, True):
                strip = pygame.Surface((w, 1), pygame.SRCALPHA)
                rgb = (242, 108, 108) if danger else (242, 196, 92)
                for x in range(w):
                    t = x / max(1, w - 1)
                    a = int(76 * ((1.0 - t) ** 1.65))
                    strip.set_at((x, 0), (rgb[0], rgb[1], rgb[2], a))
                bar = pygame.transform.scale(strip, (w, h))
                # Solid crisp vertical bar on the far left
                pygame.draw.rect(bar, (rgb[0], rgb[1], rgb[2], 245), pygame.Rect(0, 6, 3, h - 12))
                if danger:
                    self._highlight_bar_danger_cache = bar
                else:
                    self._highlight_bar_cache = bar
        return self._highlight_bar_cache, self._highlight_bar_danger_cache

    def _ensure_ledge(self, assets: AssetManager) -> pygame.Surface:
        if self._ledge_cache is not None:
            return self._ledge_cache
        ledge_x = 760
        ledge_w = VIEWPORT_W - ledge_x + 48
        ledge_h = VIEWPORT_H - self._LEDGE_Y + 48
        surf = pygame.Surface((ledge_w, ledge_h), pygame.SRCALPHA)

        tile = assets.get_scaled("sprites/tile_block.png", 44, 44)
        for ty in range(0, ledge_h, 44):
            for tx in range(0, ledge_w, 44):
                surf.blit(tile, (tx, ty))

        # Darken tiles into dramatic stone silhouette
        shade = pygame.Surface((ledge_w, ledge_h), pygame.SRCALPHA)
        shade.fill((10, 12, 20, 136))
        surf.blit(shade, (0, 0))

        # Soft vertical cliff fade into shadow near bottom
        cliff_grad = _get_vertical_gradient(
            ledge_w, ledge_h, (0, 0, 0, 0), (6, 9, 16, 232), 0
        )
        surf.blit(cliff_grad, (0, 0))

        # Crisp beveled cliff edge on the left with brass cap (no blurry fade!)
        pygame.draw.line(surf, (8, 10, 16, 240), (0, 0), (0, ledge_h), 3)
        pygame.draw.line(surf, (96, 108, 132, 165), (2, 2), (2, ledge_h), 1)
        pygame.draw.rect(surf, (186, 146, 58, 235), pygame.Rect(0, 0, 8, 10), border_radius=1)
        pygame.draw.line(surf, (8, 10, 16, 215), (2, 3), (ledge_w, 3), 4)
        pygame.draw.line(surf, (226, 182, 78, 240), (1, 1), (ledge_w, 1), 2)
        self._ledge_cache = surf
        return surf

    def _ensure_logo(self, assets: AssetManager) -> tuple[pygame.Surface, pygame.Surface]:
        if self._logo_cache is not None and self._logo_mask_cache is not None:
            return self._logo_cache, self._logo_mask_cache

        lw, lh = 460, 260
        logo = pygame.Surface((lw, lh), pygame.SRCALPHA)
        mask_total = pygame.Surface((lw, lh), pygame.SRCALPHA)

        # Eyebrow rule + tracked subtitle
        f_eye = assets.get_font("display", 14)
        pygame.draw.line(logo, (232, 190, 96, 220), (0, 14), (26, 14), 2)
        eye = _render_tracked_text(f_eye, "AN ADAPTIVE AI PLATFORMER", (232, 190, 96), tracking=3)
        logo.blit(eye, (36, 14 - eye.get_height() // 2))

        # Two-line bold metallic title
        f_title = assets.get_font("title", 96)
        lines = [("TRUST", 24), ("ISSUES", 112)]
        for text, top_y in lines:
            base = f_title.render(text, True, (255, 255, 255))
            tw, th = base.get_size()
            x0 = 0
            y0 = top_y

            # 6-step deep stone extrusion
            ext = f_title.render(text, True, (20, 12, 8))
            for step in range(6, 0, -1):
                logo.blit(ext, (x0, y0 + step))

            # 3px dark bronze outline
            out = f_title.render(text, True, (36, 22, 10))
            for dx, dy in (
                (-3, 0),
                (3, 0),
                (0, -3),
                (0, 3),
                (-2, -2),
                (2, -2),
                (-2, 2),
                (2, 2),
            ):
                logo.blit(out, (x0 + dx, y0 + dy))

            # Metallic vertical gold -> burnished amber fill
            grad = _get_vertical_gradient(
                tw, th, (255, 242, 190, 255), (214, 146, 38, 255), 0
            ).copy()
            # Bright inner rim along top third of glyphs
            sheen = _get_vertical_gradient(
                tw, max(2, th // 3), (255, 252, 232, 85), (255, 242, 190, 0), 0
            )
            grad.blit(sheen, (0, 0))
            grad.blit(base, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            logo.blit(grad, (x0, y0))
            mask_total.blit(base, (x0, y0))

        # Gold rule with diamond accent under logo
        rule_y = 228
        rule_end = 338
        pygame.draw.line(logo, (16, 12, 8, 200), (14, rule_y + 1), (rule_end, rule_y + 1), 2)
        pygame.draw.line(logo, (226, 180, 76, 235), (14, rule_y), (rule_end, rule_y), 2)
        pygame.draw.circle(logo, (248, 218, 126, 245), (rule_end, rule_y), 2)
        dx_c = 6
        diamond = [(dx_c, rule_y - 5), (dx_c + 6, rule_y), (dx_c, rule_y + 5), (dx_c - 6, rule_y)]
        pygame.draw.polygon(logo, (20, 14, 10, 220), [(px, py + 1) for px, py in diamond])
        pygame.draw.polygon(logo, (245, 206, 98, 255), diamond)
        pygame.draw.polygon(logo, (255, 242, 186, 255), diamond, width=1)

        self._logo_cache = logo
        self._logo_mask_cache = mask_total
        return logo, mask_total

    # ------------------------------------------------------------------
    # Rendering layers
    # ------------------------------------------------------------------
    def _render_background(self, surface: pygame.Surface, assets: AssetManager) -> None:
        self._ensure_bg_and_grade(assets)
        assert self._bg_cache is not None
        assert self._grade_cache is not None
        assert self._amber_glow_cache is not None

        drift_x = int(round(-48.0 + math.sin(self._t * 0.06) * 20.0 + self._parallax_x * -10.0))
        drift_y = int(round(-27.0 + math.cos(self._t * 0.05) * 10.0 + self._parallax_y * -6.0))
        surface.blit(self._bg_cache, (drift_x, drift_y))
        surface.blit(self._grade_cache, (0, 0))
        surface.blit(self._amber_glow_cache, (0, 0), special_flags=pygame.BLEND_ADD)

        shafts = self._ensure_shafts()
        for i, shaft in enumerate(shafts):
            a = int(55 + 25 * math.sin(self._t * 0.7 + i * 1.4))
            shaft.set_alpha(a)
            surface.blit(shaft, (int(round(self._parallax_x * -4.0)), 0))

    def _render_particles(self, surface: pygame.Surface) -> None:
        px_off = self._parallax_x * -14.0 * 0.6
        py_off = self._parallax_y * -8.0 * 0.6
        for p in self._particles:
            flicker = 0.55 + 0.45 * math.sin(self._t * 3.0 + float(p["phase"]))
            dot = self._get_glow_dot(int(p["r"]), bool(p["warm"]))
            dot.set_alpha(int(210 * flicker))
            cx = int(round(float(p["x"]) + px_off))
            cy = int(round(float(p["y"]) + py_off))
            surface.blit(dot, dot.get_rect(center=(cx, cy)), special_flags=pygame.BLEND_ADD)

    def _render_hero_scene(self, surface: pygame.Surface, assets: AssetManager) -> None:
        ox = self._parallax_x * -18.0
        oy = self._parallax_y * -10.0

        # Stone cliff ledge on the right
        ledge = self._ensure_ledge(assets)
        surface.blit(ledge, (int(round(760 + ox)), int(round(self._LEDGE_Y + oy))))

        # Pulsing radial crest glow behind the Vault Crest (no per-frame smoothscale)
        if self._crest_glow_cache is None:
            self._crest_glow_cache = _make_radial_glow_rgb(230, (255, 198, 92), peak=0.58)
        crest_cx = int(round(self._CREST_CX + ox))
        crest_cy = int(round(self._CREST_CY + oy))
        self._crest_glow_cache.set_alpha(int(215 + 38 * math.sin(self._t * 1.4)))
        surface.blit(
            self._crest_glow_cache,
            self._crest_glow_cache.get_rect(center=(crest_cx, crest_cy - 12)),
            special_flags=pygame.BLEND_ADD,
        )

        # Vault Crest firmly grounded on the stone ledge
        crest = assets.get_scaled("sprites/vault_crest.png", 232, 234)
        crest_sh = self._get_shadow_ellipse(216, 18)
        surface.blit(crest_sh, crest_sh.get_rect(center=(crest_cx, int(round(self._LEDGE_Y + 3 + oy)))))
        surface.blit(crest, crest.get_rect(midbottom=(crest_cx, int(round(self._LEDGE_Y + 6 + oy)))))

        # Periodic Trap Squad lunge every ~6s
        lunge_cycle = self._t % 6.0
        lunge_idx = int(self._t // 6.0) % 3
        lunge_amt = 0.0
        if lunge_cycle < 0.4:
            u = lunge_cycle / 0.4
            lunge_amt = math.sin(u * math.pi) * 18.0

        agent_specs = [
            ("sprites/agent_spike.png", 96, 70, 868, 250, (245, 92, 74)),
            ("sprites/agent_wall.png", 94, 62, 1028, 212, (118, 174, 240)),
            ("sprites/agent_hole.png", 94, 60, 1184, 306, (246, 176, 68)),
        ]
        exp_tx = self._EXPLORER_X + ox
        exp_ty = self._LEDGE_Y - 82 + oy
        for i, (path, w, h, bx, by, glow_col) in enumerate(agent_specs):
            ax = bx + ox
            ay = by + oy + math.sin(self._t * 1.3 + i * 2.0) * 8.0
            if i == lunge_idx and lunge_amt > 0.0:
                dx = exp_tx - ax
                dy = exp_ty - ay
                dist = max(1.0, math.hypot(dx, dy))
                ax += (dx / dist) * lunge_amt
                ay += (dy / dist) * lunge_amt

            # Soft shadow + eye glow behind agent
            sh = self._get_shadow_ellipse(int(w * 0.78), 16)
            surface.blit(sh, sh.get_rect(center=(int(round(ax)), int(round(ay + h * 0.48)))))
            eg = self._get_agent_glow(glow_col)
            eg.set_alpha(int(175 + 45 * math.sin(self._t * 2.4 + i)))
            surface.blit(
                eg,
                eg.get_rect(center=(int(round(ax)), int(round(ay)))),
                special_flags=pygame.BLEND_ADD,
            )

            sp = assets.get_scaled(path, w, h)
            surface.blit(sp, sp.get_rect(center=(int(round(ax)), int(round(ay)))))

        # Explorer standing on the cliff ledge
        exp_x = int(round(self._EXPLORER_X + ox))
        exp_y = int(round(self._LEDGE_Y + 2 + oy))
        exp_bob = int(round(math.sin(self._t * 2.1) * 2.0))
        exp_sh = self._get_shadow_ellipse(64, 14)
        surface.blit(exp_sh, exp_sh.get_rect(center=(exp_x, exp_y - 2)))
        exp_sp = assets.get_scaled("sprites/explorer.png", 84, 184)
        surface.blit(exp_sp, exp_sp.get_rect(midbottom=(exp_x, exp_y + exp_bob)))

    def _render_logo(self, surface: pygame.Surface, assets: AssetManager) -> None:
        logo, mask = self._ensure_logo(assets)
        k = _ease_out_cubic((self._intro_t - 0.15) / 0.8)
        if k <= 0.01:
            return
        x = self._LOGO_X
        y = int(round(104 - (1.0 - k) * 24.0))
        frame = logo.copy()

        # Subtle diagonal metallic glint sweeping across the logo every ~5s
        glint_t = self._t % 5.0
        if 0.6 <= glint_t <= 1.45 and k > 0.9:
            u = (glint_t - 0.6) / 0.85
            lw, lh = frame.get_size()
            if self._glint_surf is None:
                self._glint_surf = pygame.Surface((lw, lh), pygame.SRCALPHA)
            gs = self._glint_surf
            gs.fill((0, 0, 0, 0))
            band_x = int(lerpf(-90.0, float(lw + 90), u))
            poly = [(band_x - 26, 0), (band_x + 18, 0), (band_x - 38, lh), (band_x - 82, lh)]
            pygame.draw.polygon(gs, (255, 250, 224, 92), poly)
            gs.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            frame.blit(gs, (0, 0))

        frame.set_alpha(int(255 * k))
        surface.blit(frame, (x, y))

    def _render_menu(self, surface: pygame.Surface, assets: AssetManager) -> None:
        f_pri = assets.get_font("display", 30)
        f_std = assets.get_font("display", 26)
        f_sub = assets.get_font("body", 13)
        gold_bar, danger_bar = self._ensure_highlight_bars()

        for i, (label, _, kind) in enumerate(self._items):
            a = self._item_anim[i] if i < len(self._item_anim) else 0.0
            k = _ease_out_cubic((self._intro_t - 0.55 - i * 0.07) / 0.35)
            if k <= 0.01:
                continue

            cy = self._item_center_y(i)
            x = int(round(self._MENU_X + a * 16.0 - (1.0 - k) * 40.0))
            alpha = int(255 * k)

            # Soft left-to-right gradient highlight bar
            if a > 0.01:
                bar = danger_bar if kind == "danger" else gold_bar
                bar.set_alpha(int(255 * a * k))
                surface.blit(bar, (self._MENU_HIT_X, cy - self._MENU_HIT_H // 2))

            # Gold diamond marker sliding together with text during intro stagger
            if a > 0.02:
                mx = int(round(self._MENU_HIT_X + 10 + a * 6.0 - (1.0 - k) * 40.0))
                rad = max(1, int(round(5.5 * a)))
                pts = [(mx, cy - rad), (mx + rad, cy), (mx, cy + rad), (mx - rad, cy)]
                m_col = (255, 140, 140) if kind == "danger" else (246, 208, 96)
                m_surf = pygame.Surface((rad * 2 + 4, rad * 2 + 4), pygame.SRCALPHA)
                lpts = [(px - mx + rad + 2, py - cy + rad + 2) for px, py in pts]
                pygame.draw.polygon(m_surf, (*m_col, int(255 * a * k)), lpts)
                surface.blit(m_surf, (mx - rad - 2, cy - rad - 2))

            font = f_pri if kind == "primary" else f_std
            if kind == "danger":
                fg = _lerp_rgb((150, 160, 178), (255, 140, 140), a)
            else:
                fg = _lerp_rgb((150, 160, 178), (255, 240, 205), a)

            lbl_y = cy - (5 if kind == "primary" else 0)
            sh = font.render(label, True, (8, 10, 16))
            sh.set_alpha(int(alpha * 0.85))
            surface.blit(sh, sh.get_rect(midleft=(x, lbl_y + 2)))
            lbl = font.render(label, True, fg)
            lbl.set_alpha(alpha)
            surface.blit(lbl, lbl.get_rect(midleft=(x, lbl_y)))

            if kind == "primary":
                caption = (
                    f"Stage {self._continue_stage} of {NUM_LEVELS}"
                    if self._has_save
                    else "Begin the expedition"
                )
                cap_col = _lerp_rgb((158, 142, 104), (232, 194, 108), a)
                cap = f_sub.render(caption, True, cap_col)
                cap.set_alpha(alpha)
                surface.blit(cap, (x + 2, lbl_y + 15))

    def _render_progress_widget(self, surface: pygame.Surface, assets: AssetManager) -> None:
        k = _ease_out_cubic((self._intro_t - 0.85) / 0.45)
        if k <= 0.01:
            return
        rect = pygame.Rect(VIEWPORT_W - 332, VIEWPORT_H - 118, 300, 86)
        panel = pygame.Surface((rect.w + 24, rect.h + 24), pygame.SRCALPHA)
        local = pygame.Rect(12, 10, rect.w, rect.h)
        draw_glass_panel(
            panel,
            local,
            bg_rgba=(14, 18, 28, 205),
            border_rgba=(214, 172, 74, 210),
            radius=10,
            top_accent=True,
        )

        f_eye = assets.get_font("display", 12)
        f_big = assets.get_font("display", 20)
        f_num = assets.get_font("mono", 14)

        eye = _render_tracked_text(f_eye, "EXPEDITION", (232, 190, 96), tracking=2)
        panel.blit(eye, (local.x + 18, local.y + 13))

        stage_n = self._continue_stage if self._has_save else 1
        st_lbl = f_big.render(f"Stage {stage_n}/{NUM_LEVELS}", True, (248, 240, 222))
        panel.blit(st_lbl, (local.x + 18, local.y + 29))

        # Gear counter on the right
        gears_have = self.game_state.get_total_banked_gears()
        gears_max = NUM_LEVELS * GEARS_PER_LEVEL
        gear_sp = assets.get_scaled("sprites/golden_gear.png", 18, 18)
        g_txt = f_num.render(f"{gears_have}/{gears_max}", True, (244, 212, 122))
        panel.blit(g_txt, (local.right - 18 - g_txt.get_width(), local.y + 32))
        panel.blit(gear_sp, (local.right - 24 - g_txt.get_width() - 18, local.y + 33))

        # 6 stage completion pips
        pip_y = local.y + 62
        pip_gap = 6
        pip_w = (local.w - 36 - pip_gap * (NUM_LEVELS - 1)) // NUM_LEVELS
        for i in range(1, NUM_LEVELS + 1):
            px = local.x + 18 + (i - 1) * (pip_w + pip_gap)
            pr = pygame.Rect(px, pip_y, pip_w, 8)
            completed = bool(self.game_state.get_level_stat(i).get("completed", False))
            unlocked = i <= self.game_state.unlocked_level
            if completed:
                pygame.draw.rect(panel, (242, 198, 86), pr, border_radius=3)
                pygame.draw.line(panel, (255, 242, 190), (pr.x + 2, pr.y + 1), (pr.right - 3, pr.y + 1))
            elif unlocked:
                pygame.draw.rect(panel, (46, 54, 72), pr, border_radius=3)
                pygame.draw.rect(panel, (214, 174, 80), pr, width=1, border_radius=3)
            else:
                pygame.draw.rect(panel, (30, 34, 46), pr, border_radius=3)
                pygame.draw.rect(panel, (66, 74, 92), pr, width=1, border_radius=3)

        panel.set_alpha(int(255 * k))
        dy = int(round((1.0 - k) * 14.0))
        surface.blit(panel, (rect.x - 12, rect.y - 10 + dy))

    def _render_footer(self, surface: pygame.Surface, assets: AssetManager) -> None:
        k = _ease_out_cubic((self._intro_t - 0.85) / 0.45)
        if k <= 0.01:
            return
        strip = pygame.Surface((VIEWPORT_W, 44), pygame.SRCALPHA)
        f_chip = assets.get_font("mono", 11)
        f_hint = assets.get_font("body", 13)
        f_ver = assets.get_font("mono", 12)
        fg = (176, 186, 206)
        border = (128, 140, 164, 185)
        chip_bg = (16, 22, 34, 185)

        x = 34
        cy = 20

        def draw_chip_box(cw: int, ch: int = 20) -> pygame.Rect:
            r = pygame.Rect(x, cy - ch // 2, cw, ch)
            pygame.draw.rect(strip, chip_bg, r, border_radius=4)
            pygame.draw.rect(strip, border, r, width=1, border_radius=4)
            return r

        # Up / Down arrow chips drawn with polygons
        up_r = draw_chip_box(22)
        ucx, ucy = up_r.center
        pygame.draw.polygon(strip, fg, [(ucx, ucy - 4), (ucx - 4, ucy + 3), (ucx + 4, ucy + 3)])
        x += 26
        dn_r = draw_chip_box(22)
        dcx, dcy = dn_r.center
        pygame.draw.polygon(strip, fg, [(dcx, dcy + 4), (dcx - 4, dcy - 3), (dcx + 4, dcy - 3)])
        x += 29
        nav = f_hint.render("Navigate", True, fg)
        strip.blit(nav, nav.get_rect(midleft=(x, cy)))
        x += nav.get_width() + 24

        # ENTER chip
        ent_txt = f_chip.render("ENTER", True, (226, 232, 244))
        ent_w = ent_txt.get_width() + 14
        ent_r = draw_chip_box(ent_w)
        strip.blit(ent_txt, ent_txt.get_rect(center=ent_r.center))
        x += ent_w + 7
        sel = f_hint.render("Select", True, fg)
        strip.blit(sel, sel.get_rect(midleft=(x, cy)))
        x += sel.get_width() + 24

        # F11 chip
        f11_txt = f_chip.render("F11", True, (226, 232, 244))
        f11_w = f11_txt.get_width() + 14
        f11_r = draw_chip_box(f11_w)
        strip.blit(f11_txt, f11_txt.get_rect(center=f11_r.center))
        x += f11_w + 7
        fs_lbl = f_hint.render("Fullscreen", True, fg)
        strip.blit(fs_lbl, fs_lbl.get_rect(midleft=(x, cy)))

        # Version right-aligned
        ver = f_ver.render("v0.1.0", True, (132, 144, 166))
        strip.blit(ver, ver.get_rect(midright=(VIEWPORT_W - 32, 28)))

        strip.set_alpha(int(255 * k))
        surface.blit(strip, (0, VIEWPORT_H - 44))

    def _render_top_icons(self, surface: pygame.Surface, assets: AssetManager) -> None:
        f_btn = assets.get_font("display", 14)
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
                    cx_in = px_f - sx * arm
                    cy_in = py_f - sy * arm
                    pygame.draw.line(surface, fc, (cx_in, cy_in), (cx_in, py_f - sy), 2)
                    pygame.draw.line(surface, fc, (cx_in, cy_in), (px_f - sx, cy_in), 2)
                else:
                    pygame.draw.line(surface, fc, (px_f, py_f), (px_f - sx * arm, py_f), 2)
                    pygame.draw.line(surface, fc, (px_f, py_f), (px_f, py_f - sy * arm), 2)

        self.settings_btn.render(surface, f_btn)
        gear_sp = assets.get_scaled("sprites/golden_gear.png", 20, 20)
        if self.settings_btn.hovered:
            gear_sp = pygame.transform.rotate(gear_sp, self._t * 75.0)
        surface.blit(gear_sp, gear_sp.get_rect(center=self.settings_btn.rect.center))

    def render(self, surface: pygame.Surface, assets: AssetManager) -> None:
        self._render_background(surface, assets)
        self._render_particles(surface)
        self._render_hero_scene(surface, assets)
        self._render_logo(surface, assets)
        self._render_menu(surface, assets)
        self._render_progress_widget(surface, assets)
        self._render_footer(surface, assets)
        self._render_top_icons(surface, assets)

        # Fade in from black during opening intro
        if self._intro_t < 0.9:
            fade_a = int(round(255.0 * (1.0 - _ease_in_out_quad(self._intro_t / 0.9))))
            if fade_a > 0:
                if self._fade_overlay is None:
                    self._fade_overlay = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
                    self._fade_overlay.fill((6, 8, 14))
                self._fade_overlay.set_alpha(fade_a)
                surface.blit(self._fade_overlay, (0, 0))

        self.settings_modal.render(surface, assets)
        self.level_select.render(surface, assets)
