"""Regression checks for the vault renderer at gaps and during wall motion."""

import pygame

from trust_issues.assets import AssetManager
from trust_issues.entities import TrapWall
from trust_issues.math_utils import Vec2
from trust_issues.vault_stone import draw_arena


def test_staggered_bricks_stop_at_gaps_and_only_exposed_edges_have_trim() -> None:
    assets = AssetManager(headless=True)
    frame = pygame.Surface((280, 160), pygame.SRCALPHA)
    cells = {(x, 2) for x in (0, 1, 2, 4, 5, 6)} | {(1, 1)}
    draw_arena(frame, assets, cells)
    assert pygame.mask.from_surface(frame).count() == len(cells) * 40 * 40
    assert not pygame.mask.from_surface(frame.subsurface((120, 0, 40, 160))).count()
    assert frame.get_at((60, 84)).r < 140
    for x, y in [(60, 44), (100, 84), (180, 84)]:
        assert frame.get_at((x, y)).r > 180


def test_sliding_wall_keeps_texture_aligned_and_vacates_previous_position() -> None:
    assets = AssetManager(headless=True)
    for offset in (Vec2(80, 0), Vec2(0, -80)):
        wall = TrapWall()
        wall.configure_and_reset(Vec2(80, 140), offset, 2, 3, "a", "primary", 160, 0.26)
        wall.trigger(0)
        wall.update(1 / 60)
        frames = []
        for _ in range(3):
            wall.update(wall.move_duration / 5)
            frame = pygame.Surface((240, 240), pygame.SRCALPHA)
            wall.render(frame, assets)
            rect = pygame.Rect(round(wall.position.x) - 40, round(wall.position.y) - 60, 80, 120)
            assert frame.get_bounding_rect() == rect
            frames.append(pygame.image.tobytes(frame.subsurface(rect), "RGBA"))
        assert frames[0] == frames[1] == frames[2]


def test_ceiling_wall_has_trim_on_its_leading_edge() -> None:
    wall = TrapWall()
    wall.configure_and_reset(Vec2(20, 40), Vec2(0, 80), 1, 2, "a", "primary", 160, 0.26)
    frame = pygame.Surface((40, 80))
    wall.render(frame, AssetManager(headless=True))
    assert frame.get_at((20, 4)).r < 140
    assert frame.get_at((20, 75)).r > 180
