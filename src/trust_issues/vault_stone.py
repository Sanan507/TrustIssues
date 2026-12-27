"""Draw the vault masonry in 40 px cells without crossing a gap or a moving seam."""

from __future__ import annotations

from collections.abc import Iterator

import pygame

from .assets import AssetManager

SHEET = "sprites/vault_stone.png"


def _course(start: int, stop: int, row: int) -> Iterator[tuple[int, int]]:
    """Stagger joints. Close each exposed end with a half block when needed."""
    x = start
    while x < stop:
        width = 2 if (x + row) % 2 == 0 and x + 1 < stop else 1
        yield x, width
        x += width


def _draw_row(
    target: pygame.Surface,
    assets: AssetManager,
    start: int,
    stop: int,
    row: int,
    capped: bool,
    origin: tuple[int, int] = (0, 0),
    tint: tuple[int, int, int, int] = (255, 255, 255, 255),
    flip_y: bool = False,
) -> None:
    # The first atlas row includes the brass lip. Other rows are plain basalt.
    for col, width in _course(start, stop, row):
        w = width * 40
        atlas = assets.get_scaled(SHEET, 4 * w, 160, flip_y=flip_y)
        variant = (col * 7 + row * 11 + col // 3) % 4
        course = 0 if capped else 1 + (row + col // 2) % 3
        if flip_y:
            course = 3 - course
        brick = atlas.subsurface((variant * w, course * 40, w, 40))
        target.blit(assets.tint_surface(brick, tint), (origin[0] + col * 40, origin[1] + row * 40))


def draw_arena(target: pygame.Surface, assets: AssetManager, cells: set[tuple[int, int]]) -> None:
    def exposed(x: int, y: int) -> bool:
        return y > 0 and (x, y - 1) not in cells

    # A run ends at every gap and change in elevation, including trap cutouts.
    for col, row in cells:
        capped = exposed(col, row)
        if (col - 1, row) in cells and capped == exposed(col - 1, row):
            continue
        end = col + 1
        while (end, row) in cells and capped == exposed(end, row):
            end += 1
        _draw_row(target, assets, col, end, row, capped)


def draw_block(
    target: pygame.Surface,
    assets: AssetManager,
    pos: tuple[int, int],
    width: int,
    height: int,
    tint: tuple[int, int, int, int],
    *,
    descending: bool = False,
) -> None:
    """Anchor every course to one rounded origin so walls move as a single piece."""
    lip = height - 1 if descending else 0
    for row in range(height):
        _draw_row(target, assets, 0, width, row, row == lip, pos, tint, flip_y=descending)
