"""Distinct visual atmosphere themes for all 6 Trust-Issues stages."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from .math_utils import clamp, clampi


@dataclass(frozen=True)
class StageTheme:
    """Color grading, tile accent, and ambient particle palette for a stage."""

    level_number: int
    name: str
    bg_tint: tuple[int, int, int, int]
    overlay_rgba: tuple[int, int, int, int]
    gradient_top_rgba: tuple[int, int, int, int]
    gradient_bottom_rgba: tuple[int, int, int, int]
    vignette_color: tuple[int, int, int]
    vignette_alpha: int
    tile_tint: tuple[int, int, int, int]
    tile_accent_rgb: tuple[int, int, int]
    ambient_particle_color: tuple[int, int, int]
    gravity_glow_rgb: tuple[int, int, int] = (176, 86, 245)


STAGE_THEMES: dict[int, StageTheme] = {
    1: StageTheme(
        level_number=1,
        name="Warm Sandstone Hall",
        bg_tint=(255, 242, 222, 255),
        overlay_rgba=(238, 176, 98, 22),
        gradient_top_rgba=(255, 214, 152, 24),
        gradient_bottom_rgba=(84, 52, 28, 42),
        vignette_color=(56, 36, 20),
        vignette_alpha=46,
        tile_tint=(255, 238, 214, 255),
        tile_accent_rgb=(238, 194, 128),
        ambient_particle_color=(248, 206, 134),
    ),
    2: StageTheme(
        level_number=2,
        name="Amber-Teal Gallery",
        bg_tint=(214, 240, 238, 255),
        overlay_rgba=(42, 168, 162, 26),
        gradient_top_rgba=(48, 154, 158, 30),
        gradient_bottom_rgba=(168, 112, 46, 34),
        vignette_color=(18, 48, 52),
        vignette_alpha=54,
        tile_tint=(222, 240, 234, 255),
        tile_accent_rgb=(98, 212, 198),
        ambient_particle_color=(240, 196, 108),
    ),
    3: StageTheme(
        level_number=3,
        name="Cool Slate Ambush",
        bg_tint=(200, 216, 238, 255),
        overlay_rgba=(66, 98, 148, 34),
        gradient_top_rgba=(42, 62, 98, 44),
        gradient_bottom_rgba=(22, 32, 52, 54),
        vignette_color=(16, 24, 42),
        vignette_alpha=68,
        tile_tint=(206, 218, 238, 255),
        tile_accent_rgb=(128, 168, 224),
        ambient_particle_color=(142, 186, 240),
    ),
    4: StageTheme(
        level_number=4,
        name="Burnt Copper Gauntlet",
        bg_tint=(244, 208, 186, 255),
        overlay_rgba=(198, 86, 44, 34),
        gradient_top_rgba=(124, 46, 28, 46),
        gradient_bottom_rgba=(66, 26, 18, 60),
        vignette_color=(52, 20, 14),
        vignette_alpha=74,
        tile_tint=(242, 206, 188, 255),
        tile_accent_rgb=(238, 134, 78),
        ambient_particle_color=(246, 146, 86),
    ),
    5: StageTheme(
        level_number=5,
        name="Obsidian-Violet Gravity Core",
        bg_tint=(198, 184, 232, 255),
        overlay_rgba=(118, 56, 186, 42),
        gradient_top_rgba=(76, 32, 132, 58),
        gradient_bottom_rgba=(20, 14, 38, 74),
        vignette_color=(20, 12, 40),
        vignette_alpha=88,
        tile_tint=(204, 194, 230, 255),
        tile_accent_rgb=(188, 114, 252),
        ambient_particle_color=(198, 124, 252),
        gravity_glow_rgb=(196, 102, 255),
    ),
    6: StageTheme(
        level_number=6,
        name="Emerald-Gold Summit",
        bg_tint=(214, 242, 224, 255),
        overlay_rgba=(38, 152, 104, 32),
        gradient_top_rgba=(28, 104, 78, 40),
        gradient_bottom_rgba=(148, 118, 42, 44),
        vignette_color=(16, 42, 32),
        vignette_alpha=64,
        tile_tint=(218, 240, 224, 255),
        tile_accent_rgb=(238, 204, 96),
        ambient_particle_color=(104, 232, 168),
        gravity_glow_rgb=(184, 98, 250),
    ),
}


def get_stage_theme(level_number: int) -> StageTheme:
    """Return the theme matching level_number (clamped 1..6)."""
    return STAGE_THEMES[clampi(int(level_number), 1, 6)]


def apply_stage_theme_to_bg(bg_surf: pygame.Surface, theme: StageTheme) -> pygame.Surface:
    """Return a graded copy of bg_surf with tint, atmospheric gradient, and vignette."""
    w, h = bg_surf.get_size()
    out = bg_surf.copy()

    # 1. Multiplicative color grading tint
    tint_layer = pygame.Surface((w, h), pygame.SRCALPHA)
    tint_layer.fill(theme.bg_tint)
    out.blit(tint_layer, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

    # 2. Translucent wash overlay
    if theme.overlay_rgba[3] > 0:
        wash = pygame.Surface((w, h), pygame.SRCALPHA)
        wash.fill(theme.overlay_rgba)
        out.blit(wash, (0, 0))

    # 3. Subtle vertical atmospheric gradient (top -> bottom)
    grad = pygame.Surface((w, h), pygame.SRCALPHA)
    bands = 24
    band_h = max(1, (h + bands - 1) // bands)
    tr, tg, tb, ta = theme.gradient_top_rgba
    br, bg_, bb, ba = theme.gradient_bottom_rgba
    for i in range(bands):
        t = i / float(max(1, bands - 1))
        col = (
            int(tr + (br - tr) * t),
            int(tg + (bg_ - tg) * t),
            int(tb + (bb - tb) * t),
            int(ta + (ba - ta) * t),
        )
        if col[3] > 0:
            pygame.draw.rect(grad, col, pygame.Rect(0, i * band_h, w, band_h))
    out.blit(grad, (0, 0))

    # 4. Subtle edge vignette for stage depth and silhouette pop
    if theme.vignette_alpha > 0:
        vig = pygame.Surface((w, h), pygame.SRCALPHA)
        vr, vg, vb = theme.vignette_color
        layers = 10
        max_border = 110
        for i in range(layers):
            frac = 1.0 - (i / float(layers))
            alpha = int(theme.vignette_alpha * (frac * frac) * 0.55)
            if alpha <= 0:
                continue
            thickness = max(4, int(max_border * (i + 1) / float(layers)))
            pygame.draw.rect(
                vig,
                (vr, vg, vb, alpha),
                pygame.Rect(0, 0, w, h),
                width=thickness,
            )
        out.blit(vig, (0, 0))

    return out


def render_antigravity_cues(
    surface: pygame.Surface,
    width: int,
    height: int,
    anim_time: float,
    color: tuple[int, int, int] = (176, 86, 245),
) -> None:
    """Draw a persistent subtle violet edge glow and upward chevrons during inverted gravity."""
    pulse = 0.72 + 0.28 * math.sin(anim_time * 4.2)
    r, g, b = color
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)

    # Persistent edge glow strips (top strongest since ceiling is the floor!)
    strip_steps = 5
    for i in range(strip_steps):
        frac = 1.0 - (i / float(strip_steps))
        top_a = int(clamp(54.0 * frac * frac * pulse, 0.0, 255.0))
        side_a = int(clamp(32.0 * frac * frac * pulse, 0.0, 255.0))
        th = 4 + i * 7
        sw = 4 + i * 6
        pygame.draw.rect(overlay, (r, g, b, top_a), pygame.Rect(0, 0, width, th))
        pygame.draw.rect(overlay, (r, g, b, side_a), pygame.Rect(0, 0, sw, height))
        pygame.draw.rect(overlay, (r, g, b, side_a), pygame.Rect(width - sw, 0, sw, height))
        pygame.draw.rect(overlay, (r, g, b, side_a // 2), pygame.Rect(0, height - (th // 2), width, th // 2))

    # Subtle upward-drifting chevrons along left and right edges
    spacing = 88.0
    drift = (anim_time * 52.0) % spacing
    chev_alpha = int(clamp(125.0 * pulse, 0.0, 255.0))
    for side_x in (26, width - 26):
        y = height + spacing - drift
        while y > 96.0:
            fade = clamp(min((y - 96.0) / 80.0, (height - y) / 90.0), 0.0, 1.0)
            a = int(chev_alpha * fade)
            if a > 6:
                iy = int(round(y))
                pts = [(side_x - 8, iy + 6), (side_x, iy - 4), (side_x + 8, iy + 6)]
                pygame.draw.lines(overlay, (r, g, b, a), False, pts, 2)
                pts_hi = [(side_x - 5, iy + 9), (side_x, iy + 2), (side_x + 5, iy + 9)]
                pygame.draw.lines(overlay, (238, 212, 255, int(a * 0.72)), False, pts_hi, 1)
            y -= spacing

    surface.blit(overlay, (0, 0))
