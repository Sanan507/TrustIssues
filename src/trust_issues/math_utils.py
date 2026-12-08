"""2D vector, rectangle, interpolation, and easing helpers."""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

TAU = math.tau


def clamp(val: float, lo: float, hi: float) -> float:
    return lo if val < lo else (hi if val > hi else val)


def clampi(val: int, lo: int, hi: int) -> int:
    return lo if val < lo else (hi if val > hi else val)


def lerpf(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def move_toward(current: float, target: float, delta: float) -> float:
    if abs(target - current) <= delta:
        return target
    return current + (delta if target > current else -delta)


def signf(x: float) -> float:
    if x > 0.0:
        return 1.0
    if x < 0.0:
        return -1.0
    return 0.0


def snappedf(val: float, step: float) -> float:
    if step <= 0.0:
        return val
    return round(val / step) * step


def ease_out_quad(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 1.0 - (1.0 - t) * (1.0 - t)


def ease_in_quad(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return t * t


def ease_in_out_quad(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    if t < 0.5:
        return 2.0 * t * t
    return 1.0 - ((-2.0 * t + 2.0) ** 2) / 2.0


def ease_out_cubic(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    return 1.0 - ((1.0 - t) ** 3)


def ease_out_back(t: float) -> float:
    t = clamp(t, 0.0, 1.0)
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


@dataclass(frozen=True, slots=True)
class Vec2:
    """Immutable 2D float vector."""

    x: float = 0.0
    y: float = 0.0

    def __add__(self, other: Vec2) -> Vec2:
        return Vec2(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Vec2) -> Vec2:
        return Vec2(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> Vec2:
        return Vec2(self.x * scalar, self.y * scalar)

    def __rmul__(self, scalar: float) -> Vec2:
        return Vec2(self.x * scalar, self.y * scalar)

    def __truediv__(self, scalar: float) -> Vec2:
        return Vec2(self.x / scalar, self.y / scalar)

    def __neg__(self) -> Vec2:
        return Vec2(-self.x, -self.y)

    def length(self) -> float:
        return math.hypot(self.x, self.y)

    def distance_to(self, other: Vec2) -> float:
        return math.hypot(self.x - other.x, self.y - other.y)

    def normalized(self) -> Vec2:
        ln = self.length()
        if ln <= 1e-8:
            return Vec2(0.0, 0.0)
        return Vec2(self.x / ln, self.y / ln)

    def lerp(self, target: Vec2, t: float) -> Vec2:
        return Vec2(lerpf(self.x, target.x, t), lerpf(self.y, target.y, t))

    def move_toward(self, target: Vec2, max_delta: float) -> Vec2:
        dx = target.x - self.x
        dy = target.y - self.y
        dist = math.hypot(dx, dy)
        if dist <= max_delta or dist <= 1e-8:
            return target
        inv = max_delta / dist
        return Vec2(self.x + dx * inv, self.y + dy * inv)

    def as_int_tuple(self) -> tuple[int, int]:
        return (int(round(self.x)), int(round(self.y)))


@dataclass(frozen=True, slots=True)
class RectF:
    """Axis-aligned float rectangle with open-interval overlap intersection rules."""

    x: float
    y: float
    w: float
    h: float

    @property
    def left(self) -> float:
        return self.x

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def top(self) -> float:
        return self.y

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> Vec2:
        return Vec2(self.x + self.w * 0.5, self.y + self.h * 0.5)

    def intersects(self, other: RectF) -> bool:
        return (
            self.x < other.x + other.w
            and self.x + self.w > other.x
            and self.y < other.y + other.h
            and self.y + self.h > other.y
        )

    def grow(self, margin: float) -> RectF:
        return RectF(self.x - margin, self.y - margin, self.w + margin * 2.0, self.h + margin * 2.0)

    def translated(self, dx: float, dy: float) -> RectF:
        return RectF(self.x + dx, self.y + dy, self.w, self.h)

    def to_pygame_rect(self) -> pygame.Rect:
        return pygame.Rect(int(round(self.x)), int(round(self.y)), int(round(self.w)), int(round(self.h)))
