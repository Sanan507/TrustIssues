"""Shared cached atmospheric backdrop for cinematic Brass & Stone Vault UI screens."""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING

import pygame

from ..config import VIEWPORT_H, VIEWPORT_W
from ..math_utils import clamp, lerpf

if TYPE_CHECKING:
    from ..assets import AssetManager

_GLOW_CACHE: dict[tuple[int, tuple[int, int, int], int], pygame.Surface] = {}
_GLOW_CACHE_MAX = 32


def make_radial_glow_rgb(
    radius: int,
    color: tuple[int, int, int],
    peak: float = 1.0,
) -> pygame.Surface:
    """Build and cache an RGB radial falloff surface suitable for additive blending."""
    r = max(4, int(radius))
    pk_key = int(round(clamp(peak, 0.0, 1.0) * 100.0))
    key = (r, color, pk_key)
    cached = _GLOW_CACHE.get(key)
    if cached is not None:
        return cached

    size = r * 2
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
            f = ((1.0 - d) ** 2.15) * peak
            low.set_at(
                (xx, yy),
                (
                    min(255, int(color[0] * f)),
                    min(255, int(color[1] * f)),
                    min(255, int(color[2] * f)),
                ),
            )
    surf = pygame.transform.smoothscale(low, (size, size))
    if len(_GLOW_CACHE) >= _GLOW_CACHE_MAX:
        _GLOW_CACHE.clear()
    _GLOW_CACHE[key] = surf
    return surf


class VaultAtmosphere:
    """Cached full-bleed vault backdrop with radial accent glow and floating embers."""

    def __init__(self, seed: int = 101, particle_count: int = 28) -> None:
        self._t: float = 0.0
        self._rng = random.Random(seed)
        self._particles: list[dict[str, float | bool]] = []
        for _ in range(particle_count):
            self._particles.append(
                {
                    "x": self._rng.uniform(0.0, float(VIEWPORT_W)),
                    "y": self._rng.uniform(0.0, float(VIEWPORT_H)),
                    "vx": self._rng.uniform(-6.0, 6.0),
                    "vy": self._rng.uniform(-20.0, -6.0),
                    "r": float(self._rng.randint(1, 2)),
                    "phase": self._rng.uniform(0.0, math.tau),
                    "warm": self._rng.random() >= 0.22,
                }
            )

        self._bg_cache: pygame.Surface | None = None
        self._vignette_cache: pygame.Surface | None = None
        self._accent_glow_cache: dict[tuple[tuple[int, int, int], int, int], pygame.Surface] = {}
        self._baked_bg_cache: dict[tuple[tuple[int, int, int], int, int], pygame.Surface] = {}
        self._shadow_cache: dict[tuple[int, int], pygame.Surface] = {}

    def _ensure_base(self, assets: AssetManager) -> None:
        if self._bg_cache is None:
            self._bg_cache = assets.get_scaled("backgrounds/arena_bg.png", VIEWPORT_W, VIEWPORT_H)
        if self._vignette_cache is None:
            gw, gh = 160, 90
            vig = pygame.Surface((gw, gh), pygame.SRCALPHA)
            for yy in range(gh):
                ny = (yy + 0.5) / gh
                for xx in range(gw):
                    nx = (xx + 0.5) / gw
                    ex = (nx - 0.5) / 0.56
                    ey = (ny - 0.44) / 0.58
                    ed = math.sqrt(ex * ex + ey * ey)
                    vt = clamp((ed - 0.26) / 0.78, 0.0, 1.0)
                    vig_a = lerpf(104.0, 232.0, vt * vt * (3.0 - 2.0 * vt))
                    bot_t = clamp((ny - 0.62) / 0.38, 0.0, 1.0)
                    bot_a = bot_t * bot_t * 145.0
                    alpha = min(238, int(max(vig_a, bot_a)))
                    vig.set_at((xx, yy), (7, 10, 18, alpha))
            self._vignette_cache = pygame.transform.smoothscale(vig, (VIEWPORT_W, VIEWPORT_H))

    def _get_accent_glow(
        self,
        accent_rgb: tuple[int, int, int],
        glow_center: tuple[float, float],
    ) -> pygame.Surface:
        gx = int(round(clamp(glow_center[0], 0.0, 1.0) * 100))
        gy = int(round(clamp(glow_center[1], 0.0, 1.0) * 100))
        key = (accent_rgb, gx, gy)
        cached = self._accent_glow_cache.get(key)
        if cached is not None:
            return cached
        glow = make_radial_glow_rgb(360, accent_rgb, peak=0.34)
        if len(self._accent_glow_cache) >= 8:
            self._accent_glow_cache.clear()
        self._accent_glow_cache[key] = glow
        return glow

    def get_shadow_ellipse(self, w: int, h: int) -> pygame.Surface:
        """Return a cached soft contact shadow ellipse surface."""
        key = (max(4, int(w)), max(4, int(h)))
        cached = self._shadow_cache.get(key)
        if cached is not None:
            return cached
        surf = pygame.Surface(key, pygame.SRCALPHA)
        pygame.draw.ellipse(surf, (4, 6, 12, 148), surf.get_rect())
        if len(self._shadow_cache) >= 24:
            self._shadow_cache.clear()
        self._shadow_cache[key] = surf
        return surf

    def update(self, dt: float) -> None:
        self._t += dt
        for p in self._particles:
            nx = float(p["x"]) + float(p["vx"]) * dt
            ny = float(p["y"]) + float(p["vy"]) * dt
            if ny < -16.0:
                ny = float(VIEWPORT_H) + 12.0
                nx = self._rng.uniform(0.0, float(VIEWPORT_W))
            if nx < -16.0:
                nx = float(VIEWPORT_W) + 12.0
            elif nx > float(VIEWPORT_W) + 16.0:
                nx = -12.0
            p["x"] = nx
            p["y"] = ny

    def _get_baked_bg(
        self,
        assets: AssetManager,
        accent_rgb: tuple[int, int, int],
        glow_center: tuple[float, float],
    ) -> pygame.Surface:
        gx = int(round(clamp(glow_center[0], 0.0, 1.0) * 100))
        gy = int(round(clamp(glow_center[1], 0.0, 1.0) * 100))
        key = (accent_rgb, gx, gy)
        cached = self._baked_bg_cache.get(key)
        if cached is not None:
            return cached
        self._ensure_base(assets)
        assert self._bg_cache is not None
        assert self._vignette_cache is not None
        baked = pygame.Surface((VIEWPORT_W, VIEWPORT_H))
        baked.blit(self._bg_cache, (0, 0))
        baked.blit(self._vignette_cache, (0, 0))
        glow = self._get_accent_glow(accent_rgb, glow_center)
        glow.set_alpha(235)
        gcx = int(round(glow_center[0] * VIEWPORT_W))
        gcy = int(round(glow_center[1] * VIEWPORT_H))
        baked.blit(glow, glow.get_rect(center=(gcx, gcy)), special_flags=pygame.BLEND_ADD)
        if len(self._baked_bg_cache) >= 8:
            self._baked_bg_cache.clear()
        self._baked_bg_cache[key] = baked
        return baked

    def render(
        self,
        surface: pygame.Surface,
        assets: AssetManager,
        accent_rgb: tuple[int, int, int] = (242, 186, 82),
        glow_center: tuple[float, float] = (0.5, 0.36),
    ) -> None:
        baked = self._get_baked_bg(assets, accent_rgb, glow_center)
        surface.blit(baked, (0, 0))

        # Floating atmospheric embers
        cool_rgb = (150, 210, 255)
        for p in self._particles:
            r = int(p["r"])
            col = accent_rgb if bool(p["warm"]) else cool_rgb
            dot = make_radial_glow_rgb(max(4, r * 4), col, peak=0.85)
            flicker = 0.52 + 0.48 * math.sin(self._t * 2.8 + float(p["phase"]))
            dot.set_alpha(int(215 * flicker))
            cx = int(round(float(p["x"])))
            cy = int(round(float(p["y"])))
            surface.blit(dot, dot.get_rect(center=(cx, cy)), special_flags=pygame.BLEND_ADD)
