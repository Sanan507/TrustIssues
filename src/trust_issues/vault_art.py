"""Dusk landscapes and reusable slate platform surfaces."""

from __future__ import annotations

import math
import random
from functools import lru_cache

import pygame

from .config import VIEWPORT_H, VIEWPORT_W

# Sky, horizon, silhouette, sun position. Keep interactive objects more saturated.
_SKIES = (
    ("#49395d", "#ffbc73", "#241f39", 726, 233),
    ("#103854", "#86ebd5", "#11263e", 539, 215),
    ("#182449", "#92bfee", "#14182e", 790, 192),
    ("#52273d", "#ff905d", "#251b30", 397, 193),
    ("#261845", "#ba91fc", "#17132e", 674, 183),
    ("#123941", "#f1df99", "#102936", 563, 164),
)


@lru_cache(maxsize=24)
def glow(radius: int, rgb: tuple[int, int, int]) -> pygame.Surface:
    light = pygame.Surface((2 * radius, 2 * radius), pygame.SRCALPHA)
    for i in range(radius, 0, -1):
        pygame.draw.circle(light, (*rgb, int(175 * (1 - i / radius) ** 2)), (radius, radius), i)
    return light


def _ridge(rng: random.Random, anchors: list[int], roughness: float) -> list[int]:
    """Subdivide an art-directed horizon, keeping the valley open behind the route."""
    heights = []

    def segment(a: float, b: float, width: int, noise: float) -> None:
        if width == 1:
            heights.append(round(a))
            return
        mid = (a + b) / 2 + rng.uniform(-noise, noise)
        segment(a, mid, width // 2, noise * 0.58)
        segment(mid, b, width - width // 2, noise * 0.58)

    for a, b in zip(anchors, anchors[1:]):
        segment(a, b, VIEWPORT_W // (len(anchors) - 1), roughness)
    return heights


def _pine(s, rng, x, ground, height, color):
    tip = ground - height
    pygame.draw.line(s, color, (x, tip), (x, ground + 6), max(1, height // 32))
    pygame.draw.polygon(s, color, [(x, tip), (x - height // 10, ground + 6), (x + height // 10, ground + 6)])
    for i in range(2, 18):
        y = tip + i * height // 19
        for side in (-1, 1):
            dx = side * height * (i + 2) * rng.uniform(0.005, 0.011)
            pygame.draw.polygon(
                s, color, [(x, y - height // 7), (x + dx, y + abs(dx) * 0.45), (x, y + height // 22)]
            )


def _tower(s, x, base, shade, light):
    y = base - 103
    for dx, dy, width, height in [
        (-17, 0, 35, 120),
        (-21, -4, 43, 5),
        (-20, 35, 41, 4),
        (-14, -18, 29, 15),
        (-2, -74, 4, 58),
    ]:
        pygame.draw.rect(s, shade, (x + dx, y + dy, width, height))
    pygame.draw.polygon(s, shade, [(x - 20, y - 17), (x, y - 62), (x + 20, y - 17)])
    pygame.draw.circle(s, light, (x, y + 17), 11)
    pygame.draw.lines(s, shade, False, [(x - 5, y + 13), (x, y + 17), (x + 5, y + 10)], 2)
    for dx in (-9, -1, 7):
        pygame.draw.rect(s, light, (x + dx, y + 49, 3, 11))


@lru_cache(maxsize=2)
def skyline(level: int) -> pygame.Surface:
    """One cached dusk landscape per stage, independent of gameplay randomness."""
    top, horizon, shadow, cx, cy = _SKIES[level - 1]
    sky, sun, ink = map(pygame.Color, (top, horizon, shadow))
    rng = random.Random(level * 7919)
    w, h = VIEWPORT_W, VIEWPORT_H
    s = pygame.Surface((w, h))
    for y in range(h):
        t = max(0, min(1, (y - 60) / 380))
        pygame.draw.line(s, sky.lerp(sun, t**1.25), (0, y), (w, y))
    pale = sun.lerp("#fff6d9", 0.72)
    s.blit(glow(286, pale[:3]), (cx - 286, cy - 286))
    pygame.draw.circle(s, pale, (cx, cy), 49)
    # Thin wind-swept clouds catch the last light.
    wisps = pygame.Surface((w, h), pygame.SRCALPHA)
    for _ in range(21):
        x, y = rng.randrange(-100, w), rng.randrange(171, 385)
        col = (*pale[:3], rng.randrange(12, 46))
        for _ in range(6):
            length = rng.randrange(34, 230)
            pygame.draw.ellipse(
                wisps, col, (x + rng.randrange(-90, 60), y + rng.randrange(10), length, rng.randrange(2, 8))
            )
    s.blit(wisps, (0, 0))
    for dx, dy, span in [(89, -21, 5), (110, -12, 7), (134, -27, 4), (155, -20, 3)]:
        x, y = cx + dx, cy + dy
        pygame.draw.aalines(s, ink.lerp(sun, 0.32), False, [(x - span, y - 2), (x, y + 1), (x + span, y - 3)])
    layers = [
        ([310, 246, 352, 303, 391, 316, 344, 235, 309], 0.68, 39),
        ([343, 404, 321, 418, 450, 416, 348, 384, 310], 0.46, 24),
        ([375, 397, 478, 508, 532, 494, 449, 433, 371], 0.25, 17),
        ([425, 532, 573, 614, 660, 598, 549, 513, 454], 0.09, 12),
    ]
    for depth, (anchors, amount, noise) in enumerate(layers):
        if level % 2 == 0:
            anchors.reverse()
        if level in (3, 5):
            # A steep pass, with a clear opening under the high platforms.
            anchors = [a - int(92 * (abs(i - 4) / 4) ** 2) for i, a in enumerate(anchors)]
        elif level in (2, 6):
            anchors = [a + int(58 * math.sin(i * 0.8 + depth)) for i, a in enumerate(anchors)]
        heights = _ridge(rng, anchors, noise)
        shade = ink.lerp(sun, amount)
        pygame.draw.polygon(s, shade, [(0, h), *enumerate(heights), (w, h)])
        if depth == 1:
            x = (320, 968, 205, 965, 302, 948)[level - 1]
            _tower(s, x, heights[x], shade, pale)
        if depth >= 2:
            for x in range(0, w, 5 if depth == 2 else 11):
                height = rng.randint(12, 45) * (depth - 1)
                _pine(s, rng, x, heights[x] + height // 6, height, shade)
        if depth < 3:
            fog = pygame.Surface((w, 170), pygame.SRCALPHA)
            for y in range(170):
                pygame.draw.line(fog, (*sun[:3], min(y // 2, 170 - y)), (0, y), (w, y))
            s.blit(fog, (0, 335 + 66 * depth))
    return s


@lru_cache(maxsize=128)
def panel(accent: tuple[int, int, int], top: bool, bottom: bool, variant: int) -> pygame.Surface:
    """Continuous cut stone with a pale lip on walkable surfaces."""
    s = pygame.Surface((40, 40))
    s.fill("#101522")
    rim = pygame.Color(*accent).lerp("#efe4cf", 0.57)
    if top or bottom:
        s.fill(("#222939", "#202737", "#212838", "#1f2636")[variant])
        pygame.draw.line(s, "#171d2b", (0, 0), (0, 39))
    if top:
        s.fill("#383d49", (0, 0, 40, 9))
        s.fill(rim, (0, 0, 40, 3))
        s.fill(rim.lerp("#232838", 0.55), (0, 3, 40, 2))
        s.fill("#141b2a", (0, 9, 40, 3))
    if bottom:
        s.fill("#101522", (0, 33, 40, 7))
        s.fill(rim.lerp("#101522", 0.58), (0, 38, 40, 2))
    return s


def draw_terrain(s: pygame.Surface, cells: set[tuple[int, int]], accent: tuple[int, int, int]) -> None:
    for c, r in cells:
        top = (c, r - 1) not in cells
        bottom = (c, r + 1) not in cells and r != VIEWPORT_H // 40 - 1
        x, y = c * 40, r * 40
        s.blit(panel(accent, top, bottom, (c + r * 3) % 4), (x, y))


@lru_cache(maxsize=24)
def lift(width: int, height: int, color: tuple[int, int, int]) -> pygame.Surface:
    """Paired direction marks distinguish moving surfaces even without color."""
    s = pygame.Surface((width, height), pygame.SRCALPHA)
    c = pygame.Color(*color).lerp("#eee9d8", 0.24)
    w, h = width - 1, height - 1
    pygame.draw.polygon(s, "#101522", [(0, 0), (w, 0), (w, h - 5), (w - 5, h), (5, h), (0, h - 5)])
    s.fill(c, (0, 0, width, 3))
    s.fill(c.lerp("#101522", 0.72), (0, 3, width, 2))
    cy = height // 2 + 1
    for side in (1, -1):
        x = width // 2 + side * 8
        pygame.draw.lines(s, c, False, [(x - side * 3, cy - 3), (x, cy), (x - side * 3, cy + 3)], 2)
    return s
