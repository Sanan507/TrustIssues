"""Clocktower scenery and reusable brass-and-slate platform surfaces."""

from __future__ import annotations

import math
import random
from functools import lru_cache

import pygame

from .config import VIEWPORT_H, VIEWPORT_W

# Sky, horizon, silhouette, clock position. Keep interactive objects more saturated.
_SKIES = (
    ("#49395d", "#ffbc73", "#241f39", 660, 318),
    ("#103854", "#86ebd5", "#11263e", 842, 276),
    ("#182449", "#92bfee", "#14182e", 444, 282),
    ("#52273d", "#ff905d", "#251b30", 674, 314),
    ("#261845", "#ba91fc", "#17132e", 640, 302),
    ("#123941", "#f1df99", "#102936", 522, 292),
)


@lru_cache(maxsize=24)
def glow(radius: int, rgb: tuple[int, int, int]) -> pygame.Surface:
    light = pygame.Surface((2 * radius, 2 * radius), pygame.SRCALPHA)
    for i in range(radius, 0, -1):
        pygame.draw.circle(light, (*rgb, int(175 * (1 - i / radius) ** 2)), (radius, radius), i)
    return light


def _clock(s: pygame.Surface, x: int, y: int, color: pygame.Color, level: int) -> None:
    def point(angle: float, radius: int) -> tuple[int, int]:
        return round(x + radius * math.sin(angle)), round(y - radius * math.cos(angle))

    for radius, width in ((202, 3), (193, 9), (182, 2), (151, 3), (144, 1), (98, 2), (90, 1)):
        pygame.draw.circle(s, color, (x, y), radius, width)
    for i in range(60):
        a = math.tau * i / 60
        major = i % 5 == 0
        pygame.draw.line(s, color, point(a, 155 if major else 170), point(a, 179), 5 if major else 2)
        if major:
            pygame.draw.circle(s, color, point(a, 132), 4)
            pygame.draw.line(s, color, point(a, 100), point(a, 122), 2)
            pygame.draw.circle(s, color, point(a, 211), 3)
    for angle, length in ((-1.03 + 0.21 * level, 86), (0.76 + 0.55 * level, 144)):
        pygame.draw.polygon(s, color, [point(angle, length), point(angle + 0.13, 52),
                                       point(angle + math.pi, 30), point(angle - 0.13, 52)])
        pygame.draw.line(s, color, (x, y), point(angle, length), 3)
    pygame.draw.circle(s, color, (x, y), 22, 4)
    pygame.draw.circle(s, color, (x, y), 13)


def _gear(s: pygame.Surface, x: int, y: int, r: int, color: pygame.Color) -> None:
    teeth = max(12, r // 5)
    for i in range(teeth):
        a = math.tau * i / teeth
        b = math.pi / teeth
        pygame.draw.polygon(s, color, [
            (x + math.cos(a + b * k) * d, y + math.sin(a + b * k) * d)
            for k, d in ((-0.62, r - 4), (-0.44, r + 10), (0.44, r + 10), (0.62, r - 4))
        ])
    pygame.draw.circle(s, color, (x, y), r, 13)
    pygame.draw.circle(s, color, (x, y), r - 19, 2)
    pygame.draw.circle(s, color, (x, y), r // 3, 9)
    for i in range(8):
        a = math.tau * i / 8 + 0.32
        dx, dy = math.cos(a), math.sin(a)
        pygame.draw.line(s, color, (x + r * dx / 3, y + r * dy / 3),
                         (x + (r - 9) * dx, y + (r - 9) * dy), 13)


def _skyline(s: pygame.Surface, rng: random.Random, level: int, ink: pygame.Color,
             sun: pygame.Color, depth: int) -> None:
    shade = ink.lerp(sun, (0.48, 0.28, 0.115)[depth])
    x = 0
    while x < VIEWPORT_W:
        w = rng.randint(22, 52) + depth * 12
        y = rng.randint(335, 475) + depth * 77
        mid = x + w // 2
        pygame.draw.rect(s, shade, (x, y, w, VIEWPORT_H - y))
        pygame.draw.rect(s, shade, (x - 3, y, w + 6, 6))
        roof = rng.randrange(4)
        if roof == 0 or level == 4:
            for offset in (5, w // 2):
                h = rng.randrange(28, 106)
                pygame.draw.rect(s, shade, (x + offset, y - h, 9, h))
                pygame.draw.rect(s, shade, (x + offset - 2, y - h, 13, 5))
        else:
            if roof == 1 or level == 2:
                pygame.draw.circle(s, shade, (mid, y), w // 2)
            else:
                pygame.draw.polygon(s, shade, [(x, y), (mid, y - w), (x + w, y)])
            pygame.draw.line(s, shade, (mid, y), (mid, y - w - 26), 2)
            pygame.draw.circle(s, shade, (mid, y - w - 15), 3)
        for wy in range(y + 11, min(y + 95, VIEWPORT_H), 18):
            for wx in range(x + 6, x + w - 5, 10):
                if rng.random() < 0.36:
                    pygame.draw.rect(s, shade.lerp(sun, rng.uniform(0.2, 0.59)), (wx, wy, 3, 8))
        x += w + rng.randrange(0, 8)


@lru_cache(maxsize=2)
def skyline(level: int) -> pygame.Surface:
    """Backdrop is independent of destructible terrain and gameplay RNG."""
    top, horizon, shadow, cx, cy = _SKIES[level - 1]
    sky, sun, ink = map(pygame.Color, (top, horizon, shadow))
    rng = random.Random(level * 7919)
    w, h = VIEWPORT_W, VIEWPORT_H
    s = pygame.Surface((w, h))
    for y in range(h):
        amount = min(1, y / 446)
        pygame.draw.line(s, sky.lerp(sun, amount), (0, y), (w, y))
    for _ in range(165):
        x, y = rng.randrange(w), rng.randrange(70, 360)
        pygame.draw.circle(s, sun.lerp("white", 0.4), (x, y), 1)
    light = pygame.Surface((w, h), pygame.SRCALPHA)
    for r in range(370, 0, -3):
        pygame.draw.circle(light, (*sun[:3], int(168 * (1 - r / 370))), (cx, cy), r)
    s.blit(light, (0, 0))
    glass = pygame.Surface((w, h), pygame.SRCALPHA)
    _clock(glass, cx, cy, pygame.Color(*ink[:3], 67), level)
    for x in (cx - 266, cx + 266, cx - 406, cx + 406):
        pygame.draw.line(glass, (*ink[:3], 52), (x, 0), (x, h), 9)
        pygame.draw.line(glass, (*sun[:3], 73), (x + 6, 0), (x + 6, h), 2)
    s.blit(glass, (0, 0))
    for depth in range(3):
        _skyline(s, rng, level, ink, sun, depth)
        if depth == 0:
            for x in range(0, w, 143):
                pygame.draw.circle(s, ink.lerp(sun, 0.36), (x, 536), 77, 15)
                pygame.draw.rect(s, ink.lerp(sun, 0.36), (x - 8, 536, 16, 88))
    glass.fill((0, 0, 0, 0))
    for x, width in ((cx - 130, 88), (cx - 26, 26), (cx + 153, 55)):
        pygame.draw.polygon(glass, (255, 240, 201, 17), [(x, 0), (x + width, 0),
                                                         (x + width - 310, h), (x - 370, h)])
    s.blit(glass, (0, 0))
    # Framing arches, pendants and recessed machinery sit closer than the city.
    for side in (1, -1):
        edge = 0 if side == 1 else w
        for i, radius in enumerate((208, 176, 146)):
            points = [(edge + side * (radius - radius * math.cos(t / 48 * math.pi / 2)),
                       78 + radius - radius * math.sin(t / 48 * math.pi / 2)) for t in range(49)]
            pygame.draw.lines(s, ink.lerp(sun, 0.18 - i * 0.05), False, points, 22)
            pygame.draw.aalines(s, ink.lerp(sun, 0.37), False, points)
        for i, (offset, radius) in enumerate(((35, 113), (144, 64), (10, 86))):
            _gear(s, edge + side * offset, 422 + i * 112 + rng.randrange(-44, 44),
                  radius, ink.lerp(sun, 0.15 - i * 0.045))
        for offset in (108, 217):
            x, y = edge + side * offset, rng.randrange(145, 250)
            pygame.draw.line(s, ink, (x, 60), (x, y), 2)
            pygame.draw.circle(s, ink, (x, y), 5)
            pygame.draw.polygon(s, ink, [(x, y), (x + 11, y + 11), (x, y + 37), (x - 11, y + 11)])
            pygame.draw.polygon(s, (255, 218, 142), [(x, y + 8), (x + 6, y + 13),
                                                     (x, y + 29), (x - 6, y + 13)])
            s.blit(glow(49, (255, 184, 72)), (x - 49, y - 32))
    # Low-resolution vignette, interpolated once rather than per frame.
    veil = pygame.Surface((80, 45), pygame.SRCALPHA)
    for y in range(45):
        for x in range(80):
            dim = 29 + 111 * abs(x / 39.5 - 1) ** 3 + 64 * abs(y / 22 - 1) ** 3
            veil.set_at((x, y), (*ink[:3], int(dim)))
    s.blit(pygame.transform.smoothscale(veil, (w, h)), (0, 0))
    return s


@lru_cache(maxsize=128)
def panel(accent: tuple[int, int, int], top: bool, bottom: bool, variant: int) -> pygame.Surface:
    """A 40px panel. Resting trap floors share the same material as the safe floor."""
    s = pygame.Surface((40, 40))
    s.fill("#111626")
    face = pygame.Color(("#384154", "#333c50", "#3d4658", "#30394b")[variant])
    rim = pygame.Color(*accent)
    pygame.draw.rect(s, face, (1, 1, 38, 38), border_radius=3)
    pygame.draw.line(s, "#545c69", (2, 2), (37, 2))
    pygame.draw.line(s, "#252939", (2, 37), (37, 37), 3)
    if not top and not bottom:
        for y in (10, 30):
            pygame.draw.line(s, "#2b3345", (0, y), (39, y))
        pygame.draw.rect(s, "#22283a", (4, 4, 32, 32), 2, border_radius=4)
        pygame.draw.rect(s, "#30364a", (7, 7, 26, 26), border_radius=3)
        return s
    pygame.draw.rect(s, "#181e30", (3, 11, 34, 18), border_radius=3)
    pygame.draw.rect(s, "#566073", (4, 28, 32, 1))
    for x in (7, 32):
        pygame.draw.circle(s, "#0b1120", (x, 20), 4)
        pygame.draw.circle(s, "#ab8054", (x, 20), 2)
        pygame.draw.line(s, "#ffdc95", (x - 1, 19), (x + 1, 19))
    if variant == 0:
        pygame.draw.polygon(s, "#9e7650", [(14, 20), (20, 14), (26, 20), (20, 26)], 2)
    else:
        for y in (16, 20, 24):
            pygame.draw.line(s, "#3e485b", (13, y), (26, y), 2)
    for enabled, y, direction in ((top, 0, 1), (bottom, 39, -1)):
        if enabled:
            for i, col in enumerate((rim.lerp("white", 0.62), rim, rim, rim.lerp("#512c23", 0.43),
                                     "#241f26", "#755539", "#342830", "#111623")):
                pygame.draw.line(s, col, (0, y + i * direction), (39, y + i * direction))
            pygame.draw.line(s, "#46323a", (0, y + direction), (0, y + 4 * direction))
    return s


def draw_terrain(s: pygame.Surface, cells: set[tuple[int, int]], accent: tuple[int, int, int]) -> None:
    shade = pygame.Surface((44, 48), pygame.SRCALPHA)
    pygame.draw.rect(shade, (8, 10, 23, 80), shade.get_rect(), border_radius=5)
    for c, r in cells:
        if (c, r + 1) not in cells:
            s.blit(shade, (c * 40, r * 40 + 1))
    for c, r in cells:
        top = (c, r - 1) not in cells
        bottom = (c, r + 1) not in cells
        x, y = c * 40, r * 40
        s.blit(panel(accent, top, bottom, (c + r * 3) % 4), (x, y))
        for side in (-1, 1):
            if (c + side, r) not in cells:
                px = x if side < 0 else x + 36
                pygame.draw.rect(s, "#121726", (px, y, 4, 40))
                pygame.draw.rect(s, "#93704f", (px + 1, y + 2, 2, 36))
                for offset in (5, 31):
                    pygame.draw.rect(s, accent, (px, y + offset, 4, 4))


@lru_cache(maxsize=24)
def lift(width: int, height: int, color: tuple[int, int, int]) -> pygame.Surface:
    """Inset light strip, chamfered corners and direction marks."""
    s = pygame.Surface((width, height), pygame.SRCALPHA)
    c = pygame.Color(*color)
    w, h = width - 1, height - 1
    pygame.draw.polygon(s, "#101627", [(0, 0), (w, 0), (w, h - 6), (w - 6, h), (6, h), (0, h - 6)])
    pygame.draw.rect(s, "#39465a", (2, 3, w - 3, h - 8), border_radius=3)
    pygame.draw.rect(s, "#111928", (6, 6, w - 11, h - 10), border_radius=2)
    pygame.draw.rect(s, c, (1, 1, w - 1, 3))
    pygame.draw.line(s, c.lerp("white", 0.73), (2, 0), (w - 2, 0))
    pygame.draw.line(s, c.lerp("#162436", 0.54), (8, h - 2), (w - 8, h - 2))
    cy = height // 2 + 1
    for side in (1, -1):
        x = width // 2 + side * (width // 2 - 10)
        pygame.draw.lines(s, c, False, [(x - side * 3, cy - 3), (x, cy), (x - side * 3, cy + 3)], 2)
    if width >= 60:
        for x in range(width // 2 - 10, width // 2 + 12, 5):
            pygame.draw.line(s, c, (x - 1, cy + 2), (x + 1, cy - 2), 2)
    return s
