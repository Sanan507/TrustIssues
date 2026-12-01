"""Pixel-art sprite builders and low-resolution virtual buffer helpers (2x nearest-neighbor)."""

from __future__ import annotations

from ai2dgame.ui.themes import Color, LevelTheme

VIRTUAL_WIDTH = 540
VIRTUAL_HEIGHT = 300
PIXEL_SCALE = 2


def draw_pixel_panel(
    pg,
    surface,
    x: int,
    y: int,
    w: int,
    h: int,
    bg: Color,
    border: Color,
    highlight: Color | None = None,
    shadow: Color = (10, 10, 16),
) -> None:
    """Draw a chunky stepped pixel-art box with crisp corner notches."""
    # Outer dark shadow frame
    pg.draw.rect(surface, shadow, (x + 2, y + 2, w, h))
    # Main fill
    pg.draw.rect(surface, bg, (x, y, w, h))
    # Stepped 2px pixel border (top/bottom/left/right leaving 1px corner cutouts)
    pg.draw.rect(surface, border, (x + 1, y, w - 2, 1))
    pg.draw.rect(surface, border, (x + 1, y + h - 1, w - 2, 1))
    pg.draw.rect(surface, border, (x, y + 1, 1, h - 2))
    pg.draw.rect(surface, border, (x + w - 1, y + 1, 1, h - 2))
    if highlight is not None and w > 4:
        pg.draw.line(surface, highlight, (x + 2, y + 1), (x + w - 3, y + 1))


def build_saw_frames(pg, radius: int, theme: LevelTheme) -> tuple[object, object]:
    """Pre-render 2 pixel-art rotating sawblade frames for crisp alternation."""
    size = radius * 2 + 8
    cx = size // 2
    cy = size // 2
    frames = []
    for phase in (0, 1):
        surf = pg.Surface((size, size), pg.SRCALPHA)
        if phase == 0:
            teeth = [
                (cx - 1, 0, 3, 4),
                (cx - 1, size - 4, 3, 4),
                (0, cy - 1, 4, 3),
                (size - 4, cy - 1, 4, 3),
            ]
        else:
            d = max(3, radius - 1)
            teeth = [
                (cx - d - 2, cy - d - 2, 3, 3),
                (cx + d - 1, cy - d - 2, 3, 3),
                (cx - d - 2, cy + d - 1, 3, 3),
                (cx + d - 1, cy + d - 1, 3, 3),
            ]
        for tx, ty, tw, th in teeth:
            pg.draw.rect(surf, theme.saw_teeth, (tx, ty, tw, th))
        pg.draw.circle(surf, theme.solid_outline, (cx, cy), radius + 1)
        pg.draw.circle(surf, theme.saw_body, (cx, cy), radius)
        pg.draw.circle(surf, theme.saw_teeth, (cx, cy), max(2, radius // 2), 1)
        pg.draw.rect(surf, (30, 30, 42), (cx - 2, cy - 2, 4, 4))
        frames.append(surf)
    return frames[0], frames[1]


def draw_pixel_brick_rect(pg, surface, rx: int, ry: int, rw: int, rh: int, theme: LevelTheme) -> None:
    """Draw a tiled pixel-art stone block with mortar seams and crisp top trim."""
    if rw <= 0 or rh <= 0:
        return
    pg.draw.rect(surface, theme.solid_fill, (rx, ry, rw, rh))
    if rh >= 6:
        pg.draw.rect(surface, theme.solid_shadow, (rx, ry + rh - 3, rw, 3))
    pg.draw.rect(surface, theme.solid_top, (rx, ry, rw, min(3, rh)))

    tile_h = 12
    tile_w = 20
    for row_idx, py in enumerate(range(ry + tile_h, ry + rh - 2, tile_h)):
        pg.draw.line(surface, theme.solid_seam, (rx + 1, py), (rx + rw - 2, py))
        shift = (tile_w // 2) if row_idx % 2 == 1 else 0
        for px in range(rx + shift + tile_w, rx + rw - 2, tile_w):
            top_y = max(ry + 3, py - tile_h)
            pg.draw.line(surface, theme.solid_seam, (px, top_y), (px, py))

    # Crisp 1px pixel outline
    pg.draw.rect(surface, theme.solid_outline, (rx, ry, rw, rh), 1)
