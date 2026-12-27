"""Lightweight capped particle system for dust, dash trails, sparkles, deaths, and ambience."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

import pygame

from .config import VIEWPORT_H, VIEWPORT_W
from .math_utils import Vec2, clamp


@dataclass(slots=True)
class _Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    color: tuple[int, int, int]
    gravity: float
    drag: float
    kind: str  # "circle" | "spark"


@dataclass(slots=True)
class _AmbientMote:
    x: float
    y: float
    vx: float
    vy: float
    radius: float
    phase: float
    alpha_base: float


class ParticleSystem:
    """Fast, capped 2D particle and ambient mote renderer for locked 60 FPS gameplay."""

    def __init__(
        self,
        max_particles: int = 160,
        max_ambient: int = 24,
        viewport_w: int = VIEWPORT_W,
        viewport_h: int = VIEWPORT_H,
    ) -> None:
        self.max_particles = max(1, int(max_particles))
        self.max_ambient = max(0, int(max_ambient))
        self.viewport_w = float(viewport_w)
        self.viewport_h = float(viewport_h)
        self._particles: list[_Particle] = []
        self._ambient: list[_AmbientMote] = []
        self._ambient_color: tuple[int, int, int] = (232, 214, 184)
        self._time: float = 0.0
        self._sprite_cache: dict[tuple[int, tuple[int, int, int], int], pygame.Surface] = {}
        self._init_ambient()

    @property
    def count(self) -> int:
        return len(self._particles)

    @property
    def ambient_count(self) -> int:
        return len(self._ambient)

    def clear(self) -> None:
        self._particles.clear()

    def _init_ambient(self) -> None:
        self._ambient.clear()
        for _ in range(self.max_ambient):
            self._ambient.append(
                _AmbientMote(
                    x=random.uniform(0.0, self.viewport_w),
                    y=random.uniform(0.0, self.viewport_h),
                    vx=random.uniform(-14.0, 14.0),
                    vy=random.uniform(-18.0, -6.0),
                    radius=random.uniform(1.4, 2.8),
                    phase=random.uniform(0.0, math.tau),
                    alpha_base=random.uniform(0.16, 0.42),
                )
            )

    @staticmethod
    def _unpack_pos(pos: Vec2 | tuple[float, float]) -> tuple[float, float]:
        if isinstance(pos, Vec2):
            return pos.x, pos.y
        return float(pos[0]), float(pos[1])

    def _append(self, p: _Particle) -> None:
        if len(self._particles) >= self.max_particles:
            drop = len(self._particles) - self.max_particles + 1
            del self._particles[:drop]
        self._particles.append(p)

    def emit_dust(
        self,
        pos: Vec2 | tuple[float, float],
        gravity_dir: int = 1,
        count: int = 6,
    ) -> None:
        px, py = self._unpack_pos(pos)
        g = 1.0 if gravity_dir >= 0 else -1.0
        n = max(0, int(count))
        for _ in range(n):
            angle = random.uniform(-math.pi * 0.92, -math.pi * 0.08)
            speed = random.uniform(28.0, 105.0)
            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed * g * 0.48
            life = random.uniform(0.22, 0.42)
            shade = random.randint(185, 224)
            self._append(
                _Particle(
                    x=px + random.uniform(-8.0, 8.0),
                    y=py - 2.0 * g,
                    vx=vx,
                    vy=vy,
                    life=life,
                    max_life=life,
                    size=random.uniform(2.5, 4.8),
                    color=(shade, max(0, shade - 10), max(0, shade - 22)),
                    gravity=90.0 * g,
                    drag=4.5,
                    kind="circle",
                )
            )

    def emit_dash(
        self,
        pos: Vec2 | tuple[float, float],
        direction: int,
        count: int = 8,
    ) -> None:
        px, py = self._unpack_pos(pos)
        d = 1.0 if direction >= 0 else -1.0
        n = max(0, int(count))
        for _ in range(n):
            life = random.uniform(0.16, 0.34)
            vx = -d * random.uniform(80.0, 240.0)
            vy = random.uniform(-58.0, 58.0)
            tint = random.choice(((115, 235, 255), (170, 246, 255), (90, 200, 242)))
            self._append(
                _Particle(
                    x=px + random.uniform(-6.0, 6.0),
                    y=py + random.uniform(-32.0, -8.0),
                    vx=vx,
                    vy=vy,
                    life=life,
                    max_life=life,
                    size=random.uniform(2.2, 4.4),
                    color=tint,
                    gravity=0.0,
                    drag=5.2,
                    kind="spark",
                )
            )

    def emit_sparkle(
        self,
        pos: Vec2 | tuple[float, float],
        color: tuple[int, int, int] = (245, 206, 82),
        count: int = 14,
    ) -> None:
        px, py = self._unpack_pos(pos)
        n = max(0, int(count))
        for i in range(n):
            base_ang = (math.tau * i) / max(1, n)
            ang = base_ang + random.uniform(-0.28, 0.28)
            speed = random.uniform(55.0, 195.0)
            life = random.uniform(0.28, 0.56)
            cr = min(255, int(color[0] + random.randint(-12, 22)))
            cg = min(255, int(color[1] + random.randint(-12, 22)))
            cb = min(255, int(color[2] + random.randint(-12, 22)))
            self._append(
                _Particle(
                    x=px,
                    y=py,
                    vx=math.cos(ang) * speed,
                    vy=math.sin(ang) * speed,
                    life=life,
                    max_life=life,
                    size=random.uniform(2.2, 4.5),
                    color=(max(0, cr), max(0, cg), max(0, cb)),
                    gravity=120.0,
                    drag=3.4,
                    kind="spark",
                )
            )

    def emit_death(
        self,
        pos: Vec2 | tuple[float, float],
        color: tuple[int, int, int] = (242, 92, 79),
        count: int = 18,
    ) -> None:
        px, py = self._unpack_pos(pos)
        n = max(0, int(count))
        for _ in range(n):
            ang = random.uniform(0.0, math.tau)
            speed = random.uniform(90.0, 310.0)
            life = random.uniform(0.32, 0.68)
            if random.random() < 0.28:
                col = (255, 222, 168)
            else:
                col = (
                    max(0, min(255, color[0] + random.randint(-18, 13))),
                    max(0, min(255, color[1] + random.randint(-18, 22))),
                    max(0, min(255, color[2] + random.randint(-18, 22))),
                )
            self._append(
                _Particle(
                    x=px + random.uniform(-6.0, 6.0),
                    y=py + random.uniform(-10.0, 6.0),
                    vx=math.cos(ang) * speed,
                    vy=math.sin(ang) * speed - 65.0,
                    life=life,
                    max_life=life,
                    size=random.uniform(2.8, 5.6),
                    color=col,
                    gravity=480.0,
                    drag=2.2,
                    kind="circle",
                )
            )

    def update(
        self,
        delta: float,
        ambient_color: tuple[int, int, int] | None = None,
        gravity_dir: int = 1,
    ) -> None:
        dt = max(0.0, float(delta))
        self._time += dt
        if ambient_color is not None:
            self._ambient_color = (
                int(clamp(ambient_color[0], 0, 255)),
                int(clamp(ambient_color[1], 0, 255)),
                int(clamp(ambient_color[2], 0, 255)),
            )

        alive: list[_Particle] = []
        for p in self._particles:
            p.life -= dt
            if p.life <= 0.0:
                continue
            damp = max(0.0, 1.0 - p.drag * dt)
            p.vx *= damp
            p.vy = p.vy * damp + p.gravity * dt
            p.x += p.vx * dt
            p.y += p.vy * dt
            alive.append(p)
        self._particles = alive

        g = 1.0 if gravity_dir >= 0 else -1.0
        for m in self._ambient:
            drift = math.sin(self._time * 1.4 + m.phase) * 10.0
            m.x += (m.vx + drift) * dt
            vy_dir = -abs(m.vy) * 1.9 if g < 0 else m.vy
            m.y += vy_dir * dt
            if m.x < -8.0:
                m.x = self.viewport_w + 8.0
            elif m.x > self.viewport_w + 8.0:
                m.x = -8.0
            if m.y < -8.0:
                m.y = self.viewport_h + 8.0
            elif m.y > self.viewport_h + 8.0:
                m.y = -8.0

    def _get_circle_sprite(self, radius: int, color: tuple[int, int, int], alpha_q: int) -> pygame.Surface:
        key = (radius, color, alpha_q)
        cached = self._sprite_cache.get(key)
        if cached is not None:
            return cached
        if len(self._sprite_cache) >= 512:
            self._sprite_cache.clear()
        d = max(2, radius * 2 + 2)
        surf = pygame.Surface((d, d), pygame.SRCALPHA)
        pygame.draw.circle(surf, (*color, alpha_q), (d // 2, d // 2), max(1, radius))
        self._sprite_cache[key] = surf
        return surf

    def render(self, surface: pygame.Surface, *, bursts: bool = True) -> None:
        # Soft ambient motes
        ac = self._ambient_color
        for m in self._ambient:
            twinkle = 0.65 + 0.35 * math.sin(self._time * 2.2 + m.phase)
            alpha_q = (int(clamp(m.alpha_base * twinkle * 255.0, 24.0, 140.0)) // 16) * 16
            rad = max(1, int(round(m.radius)))
            sp = self._get_circle_sprite(rad, ac, max(16, alpha_q))
            surface.blit(sp, (int(round(m.x)) - sp.get_width() // 2, int(round(m.y)) - sp.get_height() // 2))

        if not bursts:
            return
        # Dynamic burst particles
        for p in self._particles:
            ratio = clamp(p.life / max(1e-4, p.max_life), 0.0, 1.0)
            alpha = int(clamp(ratio * 255.0, 0.0, 255.0))
            if alpha <= 8:
                continue
            rad = max(1, int(round(p.size * (0.45 + 0.55 * ratio))))
            if p.kind == "spark":
                alpha_q = max(16, (alpha // 16) * 16)
                sp = self._get_circle_sprite(rad, p.color, alpha_q)
                ix = int(round(p.x))
                iy = int(round(p.y))
                surface.blit(sp, (ix - sp.get_width() // 2, iy - sp.get_height() // 2))
                tx = ix - int(round(p.vx * 0.025))
                ty = iy - int(round(p.vy * 0.025))
                if tx != ix or ty != iy:
                    pygame.draw.line(surface, p.color, (tx, ty), (ix, iy), max(1, rad // 2))
            else:
                alpha_q = max(16, (alpha // 16) * 16)
                sp = self._get_circle_sprite(rad, p.color, alpha_q)
                bx = int(round(p.x)) - sp.get_width() // 2
                by = int(round(p.y)) - sp.get_height() // 2
                surface.blit(sp, (bx, by))
