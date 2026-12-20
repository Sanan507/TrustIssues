"""Reusable handcrafted Brass & Stone Vault UI primitives for Trust-Issues."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import pygame

from ..config import (
    GLASS_ACCENT_DEFAULT,
    GOLD_BORDER,
    GOLD_HOVER,
    GOLD_NORMAL,
    GOLD_PRESSED,
    GOLD_TEXT,
    PANEL_BG,
    PANEL_BORDER,
    TEXT_LIGHT,
)

# Bounded gradient cache to keep 60 FPS with zero per-frame pixel loops
_GRAD_CACHE: dict[
    tuple[int, int, tuple[int, int, int, int], tuple[int, int, int, int], int],
    pygame.Surface,
] = {}
_GRAD_CACHE_MAX = 128
_PANEL_CACHE: dict[
    tuple[int, int, tuple[int, int, int, int], tuple[int, int, int, int], int, bool],
    pygame.Surface,
] = {}
_PANEL_CACHE_MAX = 64


def _clamp_ch(v: int) -> int:
    return 0 if v < 0 else (255 if v > 255 else v)


def _shift_rgba(rgba: tuple[int, int, int, int], delta: int) -> tuple[int, int, int, int]:
    return (_clamp_ch(rgba[0] + delta), _clamp_ch(rgba[1] + delta), _clamp_ch(rgba[2] + delta), rgba[3])


def _get_vertical_gradient(
    w: int,
    h: int,
    top_rgba: tuple[int, int, int, int],
    bot_rgba: tuple[int, int, int, int],
    radius: int,
) -> pygame.Surface:
    w = max(1, int(w))
    h = max(1, int(h))
    r = max(0, min(radius, min(w, h) // 2))
    key = (w, h, top_rgba, bot_rgba, r)
    cached = _GRAD_CACHE.get(key)
    if cached is not None:
        return cached

    # Build 1px-wide vertical gradient strip and scale smoothly to (w, h)
    strip = pygame.Surface((1, h), pygame.SRCALPHA)
    denom = max(1, h - 1)
    for y in range(h):
        t = y / denom
        c = (
            int(top_rgba[0] + (bot_rgba[0] - top_rgba[0]) * t),
            int(top_rgba[1] + (bot_rgba[1] - top_rgba[1]) * t),
            int(top_rgba[2] + (bot_rgba[2] - top_rgba[2]) * t),
            int(top_rgba[3] + (bot_rgba[3] - top_rgba[3]) * t),
        )
        strip.set_at((0, y), c)
    grad = pygame.transform.scale(strip, (w, h))

    if r > 0:
        mask = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), pygame.Rect(0, 0, w, h), border_radius=r)
        grad.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    if len(_GRAD_CACHE) >= _GRAD_CACHE_MAX:
        _GRAD_CACHE.clear()
    _GRAD_CACHE[key] = grad
    return grad


def _draw_brass_rivets(surface: pygame.Surface, rect: pygame.Rect, alpha: int = 210) -> None:
    """Draw 4 subtle chamfered brass corner rivets on larger vault panels."""
    inset = 9
    pts = (
        (rect.x + inset, rect.y + inset),
        (rect.right - inset, rect.y + inset),
        (rect.x + inset, rect.bottom - inset),
        (rect.right - inset, rect.bottom - inset),
    )
    riv = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    for gx, gy in pts:
        lx, ly = gx - rect.x, gy - rect.y
        pygame.draw.circle(riv, (10, 12, 18, int(alpha * 0.85)), (lx, ly + 1), 3)
        pygame.draw.circle(riv, (168, 128, 52, alpha), (lx, ly), 2)
        riv.set_at((lx - 1, ly - 1), (245, 218, 140, alpha))
    surface.blit(riv, rect.topleft)


def draw_glass_panel(
    surface: pygame.Surface,
    rect: pygame.Rect,
    bg_rgba: tuple[int, int, int, int] = PANEL_BG,
    border_rgba: tuple[int, int, int, int] = PANEL_BORDER,
    radius: int = 10,
    top_accent: bool = True,
) -> None:
    """Draw a beveled Brass & Stone Vault panel with gradient body, sheen, and rivets."""
    if rect.w < 2 or rect.h < 2:
        return
    r = max(0, min(radius, min(rect.w, rect.h) // 2))
    pkey = (rect.w, rect.h, bg_rgba, border_rgba, r, top_accent)
    cached_panel = _PANEL_CACHE.get(pkey)
    if cached_panel is not None:
        surface.blit(cached_panel, (rect.x - 10, rect.y - 7))
        return

    # Bake drop shadow + gradient body + bevel border + rivets once into padded SRCALPHA surface
    panel_surf = pygame.Surface((rect.w + 20, rect.h + 20), pygame.SRCALPHA)
    pygame.draw.rect(
        panel_surf,
        (4, 6, 10, 62),
        pygame.Rect(10, 15, rect.w, rect.h),
        border_radius=r + 1,
    )
    pygame.draw.rect(
        panel_surf,
        (4, 6, 10, 96),
        pygame.Rect(10, 11, rect.w, rect.h),
        border_radius=r,
    )

    # Rich vertical stone-obsidian gradient
    top_col = _shift_rgba(bg_rgba, 16)
    bot_col = _shift_rgba(bg_rgba, -10)
    body = _get_vertical_gradient(rect.w, rect.h, top_col, bot_col, r).copy()

    # Subtle inner top specular sheen
    if r < rect.w // 2:
        sheen_alpha = min(255, int(bg_rgba[3] * 0.24))
        pygame.draw.line(
            body,
            (255, 240, 200, sheen_alpha),
            (max(2, r), 2),
            (max(2, rect.w - r - 1), 2),
            1,
        )

    # Dark outer stone bevel + crisp brass/accent inner border
    pygame.draw.rect(body, (8, 10, 16, min(255, bg_rgba[3])), pygame.Rect(0, 0, rect.w, rect.h), 2, r)
    inner_r = max(0, r - 1)
    pygame.draw.rect(
        body,
        border_rgba,
        pygame.Rect(1, 1, rect.w - 2, rect.h - 2),
        width=1,
        border_radius=inner_r,
    )

    if top_accent and rect.w > r * 2 + 8:
        bright_top = (
            _clamp_ch(border_rgba[0] + 28),
            _clamp_ch(border_rgba[1] + 24),
            _clamp_ch(border_rgba[2] + 18),
            min(255, border_rgba[3] + 20),
        )
        pygame.draw.line(body, bright_top, (r, 1), (rect.w - r - 1, 1), 1)

    panel_surf.blit(body, (10, 7))

    if rect.w >= 140 and rect.h >= 64:
        local_rect = pygame.Rect(10, 7, rect.w, rect.h)
        _draw_brass_rivets(panel_surf, local_rect, alpha=min(210, border_rgba[3]))

    if len(_PANEL_CACHE) >= _PANEL_CACHE_MAX:
        _PANEL_CACHE.clear()
    _PANEL_CACHE[pkey] = panel_surf
    surface.blit(panel_surf, (rect.x - 10, rect.y - 7))


def draw_outlined_text(
    surface: pygame.Surface,
    text: str,
    font: pygame.font.Font,
    color: tuple[int, int, int],
    outline_color: tuple[int, int, int],
    pos: tuple[int, int],
    center: bool = False,
    outline_px: int = 2,
) -> pygame.Rect:
    """Render crisp outlined text onto `surface`."""
    main = font.render(text, True, color)
    out = font.render(text, True, outline_color)
    rect = main.get_rect(center=pos) if center else main.get_rect(topleft=pos)
    for dx in (-outline_px, 0, outline_px):
        for dy in (-outline_px, 0, outline_px):
            if dx == 0 and dy == 0:
                continue
            surface.blit(out, rect.move(dx, dy))
    surface.blit(main, rect)
    return rect


def draw_hero_title(
    surface: pygame.Surface,
    text: str,
    font: pygame.font.Font,
    center: tuple[int, int],
    rule_half_w: int = 165,
) -> pygame.Rect:
    """Render a metallic gold extruded hero logo with brass flourish divider underneath."""
    base_mask_surf = font.render(text, True, (255, 255, 255))
    tw, th = base_mask_surf.get_size()
    rect = base_mask_surf.get_rect(center=center)

    # Extruded deep stone shadow
    shadow = font.render(text, True, (18, 12, 8))
    for step in range(5, 0, -1):
        surface.blit(shadow, rect.move(0, step))

    # Crisp dark bronze outline
    outline = font.render(text, True, (34, 22, 10))
    for dx, dy in ((-3, 0), (3, 0), (0, -3), (0, 3), (-2, -2), (2, -2), (-2, 2), (2, 2)):
        surface.blit(outline, rect.move(dx, dy))

    # Metallic vertical champagne-gold -> burnished amber fill
    grad = _get_vertical_gradient(tw, th, (255, 240, 178, 255), (218, 154, 42, 255), 0).copy()
    mask_surf = font.render(text, True, (255, 255, 255))
    grad.blit(mask_surf, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    surface.blit(grad, rect.topleft)

    # Decorative brass rules flanking a central diamond below logo
    rule_y = rect.bottom + 8
    cx = center[0]
    for side in (-1, 1):
        x0 = cx + side * 14
        x1 = cx + side * rule_half_w
        pygame.draw.line(surface, (16, 12, 8), (x0, rule_y + 1), (x1, rule_y + 1), 2)
        pygame.draw.line(surface, (222, 176, 74), (x0, rule_y), (x1, rule_y), 2)
        pygame.draw.circle(surface, (248, 218, 126), (x1, rule_y), 2)
    diamond = [(cx, rule_y - 5), (cx + 6, rule_y), (cx, rule_y + 5), (cx - 6, rule_y)]
    pygame.draw.polygon(surface, (20, 14, 10), [(px, py + 1) for px, py in diamond])
    pygame.draw.polygon(surface, (245, 206, 98), diamond)
    pygame.draw.polygon(surface, (255, 242, 186), diamond, width=1)
    return rect


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> list[str]:
    """Word-wrap text to fit within `max_width` pixels."""
    words = text.split(" ")
    lines: list[str] = []
    cur = ""
    for word in words:
        cand = word if not cur else f"{cur} {word}"
        if font.size(cand)[0] <= max_width:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines or [""]


@dataclass
class Button:
    """Tactile 3D beveled button in brass-gold, vault-slate, or crimson-seal style."""

    rect: pygame.Rect
    text: str
    on_click: Callable[[], None] | None = None
    style: str = "glass"  # "gold", "glass", or "danger"
    accent: tuple[int, int, int, int] = GLASS_ACCENT_DEFAULT
    font_size: int = 15
    disabled: bool = False
    visible: bool = True
    hovered: bool = False
    pressed: bool = False
    focused: bool = False

    def handle_event(self, event: pygame.event.Event, mouse_pos: tuple[int, int]) -> bool:
        if not self.visible or self.disabled:
            self.hovered = False
            self.pressed = False
            return False
        self.hovered = self.rect.collidepoint(mouse_pos)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and self.hovered:
            self.pressed = True
            return True
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            was_pressed = self.pressed
            self.pressed = False
            if was_pressed and self.hovered:
                if self.on_click is not None:
                    self.on_click()
                return True
        return False

    def update_hover(self, mouse_pos: tuple[int, int]) -> None:
        if not self.visible or self.disabled:
            self.hovered = False
            self.pressed = False
            return
        self.hovered = self.rect.collidepoint(mouse_pos)

    def render(self, surface: pygame.Surface, font: pygame.font.Font) -> None:
        if not self.visible or self.rect.w < 4 or self.rect.h < 4:
            return
        w, h = self.rect.w, self.rect.h
        radius = min(8, h // 3)
        lip_h = 3 if self.style == "gold" else 2
        press_off = 2 if (self.pressed and not self.disabled) else 0

        if self.style == "gold":
            if self.disabled:
                top_bg, bot_bg = (68, 72, 82, 220), (48, 52, 60, 220)
                lip_col = (30, 33, 40, 230)
                border = (92, 98, 112, 195)
                sheen = (140, 148, 162, 70)
                fg = (158, 164, 178)
                text_bevel = None
            elif self.pressed:
                top_bg = (*GOLD_PRESSED, 255)
                bot_bg = (164, 116, 28, 255)
                lip_col = (98, 66, 14, 255)
                border = (*GOLD_BORDER, 255)
                sheen = (255, 238, 180, 95)
                fg = GOLD_TEXT
                text_bevel = (242, 200, 96)
            elif self.hovered:
                top_bg = (255, 228, 128, 255)
                bot_bg = (*GOLD_HOVER, 255)
                lip_col = (146, 98, 22, 255)
                border = (255, 242, 184, 255)
                sheen = (255, 250, 220, 180)
                fg = GOLD_TEXT
                text_bevel = (255, 234, 150)
            else:
                top_bg = (246, 208, 96, 255)
                bot_bg = (*GOLD_NORMAL, 255)
                lip_col = (132, 88, 20, 255)
                border = (*GOLD_BORDER, 235)
                sheen = (255, 244, 196, 145)
                fg = GOLD_TEXT
                text_bevel = (252, 224, 134)
        elif self.style == "danger":
            if self.disabled:
                top_bg, bot_bg = (58, 38, 42, 210), (42, 26, 30, 210)
                lip_col = (26, 14, 18, 220)
                border = (96, 68, 72, 175)
                sheen = (180, 120, 128, 60)
                fg = (158, 140, 144)
                text_bevel = None
            elif self.pressed:
                top_bg, bot_bg = (106, 28, 38, 248), (78, 18, 26, 248)
                lip_col = (48, 10, 16, 255)
                border = (224, 96, 104, 255)
                sheen = (255, 168, 172, 65)
                fg = (244, 214, 218)
                text_bevel = (40, 10, 14)
            elif self.hovered:
                top_bg, bot_bg = (168, 48, 60, 246), (124, 30, 42, 246)
                lip_col = (70, 16, 22, 255)
                border = (255, 138, 144, 255)
                sheen = (255, 198, 202, 120)
                fg = (255, 246, 246)
                text_bevel = (52, 12, 18)
            else:
                top_bg, bot_bg = (132, 36, 46, 236), (92, 22, 32, 236)
                lip_col = (54, 12, 18, 245)
                border = (212, 92, 102, 215)
                sheen = (255, 178, 182, 85)
                fg = (252, 230, 232)
                text_bevel = (42, 10, 16)
        else:
            if self.disabled:
                top_bg, bot_bg = (40, 46, 58, 210), (28, 32, 42, 210)
                lip_col = (16, 20, 28, 220)
                border = (68, 76, 94, 175)
                sheen = (140, 150, 168, 45)
                fg = (136, 146, 164)
                text_bevel = None
            elif self.pressed:
                top_bg, bot_bg = (22, 27, 38, 245), (16, 20, 28, 245)
                lip_col = (8, 10, 16, 255)
                border = self.accent
                sheen = (220, 200, 160, 40)
                fg = (218, 224, 236)
                text_bevel = (8, 10, 16)
            elif self.hovered:
                top_bg, bot_bg = (48, 56, 74, 246), (30, 36, 48, 246)
                lip_col = (12, 16, 24, 255)
                border = (228, 186, 86, 240)
                sheen = (255, 236, 190, 95)
                fg = (255, 248, 232)
                text_bevel = (10, 12, 18)
            else:
                top_bg, bot_bg = (36, 42, 56, 238), (22, 26, 36, 238)
                lip_col = (10, 12, 18, 245)
                border = self.accent
                sheen = (214, 222, 240, 62)
                fg = TEXT_LIGHT
                text_bevel = (10, 12, 18)

        # Grounded contact shadow under button
        if not self.pressed:
            sh = pygame.Surface((w + 6, h + 6), pygame.SRCALPHA)
            pygame.draw.rect(sh, (0, 0, 0, 92), pygame.Rect(3, 4, w, h), border_radius=radius)
            surface.blit(sh, (self.rect.x - 3, self.rect.y - 1))

        # 3D bottom lip base
        lip_rect = pygame.Rect(self.rect.x, self.rect.y + press_off, w, h)
        pygame.draw.rect(surface, lip_col, lip_rect, border_radius=radius)

        # Beveled gradient top face
        face_h = max(4, h - (lip_h if press_off == 0 else 1))
        face = _get_vertical_gradient(w, face_h, top_bg, bot_bg, radius).copy()
        if w > radius * 2 + 4:
            pygame.draw.line(face, sheen, (radius, 1), (w - radius - 1, 1), 1)
        pygame.draw.rect(face, border, pygame.Rect(0, 0, w, face_h), width=1, border_radius=radius)
        surface.blit(face, (self.rect.x, self.rect.y + press_off))

        # Crisp keyboard focus ring
        if self.focused and not self.disabled:
            pygame.draw.rect(
                surface,
                (250, 218, 112),
                self.rect.inflate(6, 6),
                width=2,
                border_radius=radius + 3,
            )

        # Centered label with subtle engraved bevel
        center_pos = (self.rect.centerx, self.rect.y + press_off + face_h // 2)
        if text_bevel is not None:
            bevel_y = 1 if self.style == "gold" else -1
            bev = font.render(self.text, True, text_bevel)
            surface.blit(bev, bev.get_rect(center=(center_pos[0], center_pos[1] + bevel_y)))
        lbl = font.render(self.text, True, fg)
        surface.blit(lbl, lbl.get_rect(center=center_pos))
