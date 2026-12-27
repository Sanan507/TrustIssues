"""Vault effects. All timing is visual, with no simulation RNG or physics writes."""

import math
from functools import lru_cache

import pygame

from .config import VIEWPORT_H
from .entities.player import PLAYER_HEIGHT

GOLD = (255, 172, 29)
MINT = (39, 245, 164)
ICE = (46, 220, 254)


@lru_cache(maxsize=192)
def _glow(w, h, rgb, level):
    image = pygame.Surface((2 * w, 2 * h))
    for i in range(32, 0, -1):
        radius = i / 32
        rect = image.get_rect().inflate(round(2 * w * (radius - 1)), round(2 * h * (radius - 1)))
        pygame.draw.ellipse(image, tuple(round(c * level / 32 * (1 - radius)) for c in rgb), rect)
    return image


def light(dst, x, y, w, h, rgb, opacity):
    w, h = max(1, round(w)), max(1, round(h))
    level = round(32 * opacity)
    if level:
        dst.blit(_glow(w, h, rgb, level), (round(x) - w, round(y) - h), special_flags=pygame.BLEND_RGB_ADD)


def polygon(dst, color, alpha, points):
    if alpha <= 0:
        return
    x, y = (math.floor(min(axis)) for axis in zip(*points))
    local = [(round(px - x), round(py - y)) for px, py in points]
    shape = pygame.Surface(tuple(max(axis) + 1 for axis in zip(*local)), pygame.SRCALPHA)
    pygame.draw.polygon(shape, (*color, round(255 * min(alpha, 1))), local)
    dst.blit(shape, (x, y))


def star(dst, x, y, r, a, color):
    if r < 0.6:
        return
    polygon(
        dst,
        color,
        a,
        [
            (x + dx * r, y + dy * r)
            for dx, dy in (
                (0, -1),
                (0.22, -0.2),
                (0.78, 0),
                (0.2, 0.2),
                (0, 1),
                (-0.2, 0.2),
                (-0.78, 0),
                (-0.18, -0.2),
            )
        ],
    )


def dust(dst, x, y, u, n, gravity=1):
    if not 0 <= u < 1:
        return
    r = 5 - 4 * u
    for i in range(n):
        xx = x + (1 if i % 2 else -1) * (6 + (17 + i * 3) * u)
        yy = y - gravity * (4 + i % 4 * 5) * 4 * u * (1 - u)
        color = (255, 223, 164) if i % 3 else (184, 119, 65)
        polygon(
            dst,
            color,
            0.9 * (1 - u),
            [
                (xx - 1.6 * r, yy),
                (xx - r, yy - gravity * r),
                (xx + 2 * r, yy - gravity),
                (xx + r, yy + gravity * r * 0.5),
            ],
        )
        light(dst, xx, y - gravity * (4 + 6 * u), 15, 6, (229, 175, 102), 0.13 * (1 - u))


def portal_light(dst, x, y, gravity, t, v=0):
    pulse = 0.5 + 0.5 * math.sin(t * 0.09)
    light(dst, x, y - 27 * gravity, 54 + v * 36, 67 + v * 38, MINT, 0.18 + pulse * 0.06 + v * 0.28)
    light(dst, x, y + gravity, 65, 5, (68, 255, 190), 0.35 + v * 0.4)
    for k in range(13):
        u = (t / 99 + k * 0.377) % 1
        angle = k * 2.4 + u * 3
        r = 24 + 12 * math.sin(k * 3) + v * 50
        star(
            dst,
            x + r * math.cos(angle),
            y - gravity * (2 + u * (87 + 40 * v)),
            1.8 + k % 3 + v * 3,
            math.sin(math.pi * u) * 0.96,
            (172, 255, 218),
        )


def pickup(dst, x, y, u, banked):
    for k in range(10):
        a = k * math.tau / 10 + 0.3
        r = 14 + (40 + 12 * (k % 3)) * (1 - (1 - u) ** 3)
        color = (158, 238, 255) if banked else (255, 203, 77)
        star(
            dst,
            x + r * math.cos(a),
            y + r * math.sin(a) + u * u * 14,
            (1 - u) * (5 + k % 4),
            1 - u * u,
            color if k % 2 else (255, 248, 203),
        )
    light(dst, x, y, 52, 52, ICE if banked else (255, 169, 35), 0.49 * (1 - u))


def streak(dst, x, y, age, direction):
    u = age / 18
    opacity = math.sin(math.pi * u**0.7)
    w = min(132, 26 + age * 14)
    for k in range(5):
        yy = y + (k - 2) * 9
        xx = x - direction * (13 + k % 2 * 12 + 50 * u * u)
        length = w * (1 - k % 3 * 0.21)
        light(dst, xx - direction * length * 0.48, yy, length * 0.66, 5, ICE, 0.28 * opacity)
        polygon(
            dst,
            (241, 255, 255) if k % 2 else (121, 239, 255),
            opacity,
            [
                (xx - direction * length, yy + 2),
                (xx - direction * 3, yy - 1),
                (xx, yy + 1),
                (xx - direction * length * 0.26, yy + 2),
            ],
        )


class VaultEffects:
    def __init__(self, settings):
        self.settings = settings
        self.t = 0.0
        self.reset()

    def reset(self):
        self.bursts = []
        self.pickups = []
        self.dash = None
        self.pit = None
        self.clear = None
        self.contacts = {}

    def jump(self, pos, gravity):
        self.bursts.append((self.t, pos.x, pos.y, 7, gravity))

    def land(self, pos, gravity, speed):
        self.bursts.append((self.t, pos.x, pos.y, 11 if speed > 360 else 9, gravity))

    def start_dash(self, pos, direction, gravity):
        self.dash = (self.t, pos.y - (30 if gravity > 0 else PLAYER_HEIGHT - 30), direction)

    def collect(self, gear):
        self.pickups.append((self.t, gear.position.x, gear.position.y, gear.already_banked))

    def update(self, dt, walls, floors):
        self.t += dt * 60
        self.bursts = [b for b in self.bursts if self.t - b[0] < 21]
        self.pickups = [b for b in self.pickups if self.t - b[0] < 28]
        # Use the real seam where each trap begins to move, including suspended walls.
        for obj in (*walls, *floors):
            key = id(obj)
            if not obj.visible or obj.state not in ("MOVING", "MOVING_HOME", "OPEN"):
                self.contacts.pop(key, None)
                continue
            if self.contacts.get(key) == obj.state:
                continue
            self.contacts[key] = obj.state
            rect = obj.solid_rect
            if obj.state == "OPEN":
                edges = [(rect.left, rect.top), (rect.right, rect.top)]
            else:
                delta = obj.move_offset
                sign = 1 if obj.state == "MOVING" else -1
                if abs(delta.y) >= abs(delta.x):
                    y = rect.top if sign * delta.y < 0 else rect.bottom
                    edges = [(rect.left, y), (rect.right, y)]
                else:
                    x = rect.left if sign * delta.x < 0 else rect.right
                    edges = [(x, rect.top), (x, rect.bottom)]
            for x, y in edges:
                self.bursts.append((self.t, x, y, 6, 1))

    def render(self, dst, player, gears, portals):
        for portal in portals:
            if not self.clear or self.clear[:2] != (portal.position.x, portal.position.y):
                portal_light(
                    dst, portal.position.x, portal.position.y, -1 if portal.is_inverted else 1, self.t
                )
        for gear in gears:
            if gear.visible and not gear.collected:
                x = gear.position.x
                y = gear.position.y + math.sin(gear._time * 3.4) * 5
                h = (1 + math.cos(self.t * 0.12 + x)) * 0.5
                light(dst, x, y, 30, 30, ICE if gear.already_banked else GOLD, 0.19)
                star(dst, x + 10, y - 11, 8 * h, h, (255, 245, 192))
        if player.on_floor and abs(player.velocity.x) > 30 and not player.is_dead:
            g = player.gravity_dir
            dust(
                dst,
                player.position.x - math.copysign(12, player.velocity.x),
                player.position.y - (PLAYER_HEIGHT if g < 0 else 0),
                self.t % 14 / 14,
                4,
                g,
            )
        for t, x, y, n, g in self.bursts:
            u = (self.t - t) / 21
            if n == 6:
                light(dst, x, y, 15, 6, (255, 158, 46), 0.48 * (1 - u))
            dust(dst, x, y - (PLAYER_HEIGHT if g < 0 else 0), u, n, g)
        for t, x, y, banked in self.pickups:
            pickup(dst, x, y, (self.t - t) / 28, banked)
        if self.dash and not player.is_dead:
            t, y, direction = self.dash
            if self.t - t < 18:
                streak(dst, player.position.x, y, self.t - t, direction)

    def _impact(self, dst, elapsed):
        # Apply only to the world area of the transition, never the HUD or the simulation.
        if not self.settings.screen_shake_enabled or elapsed >= 0.2:
            return
        dy = round(2.3 * math.cos(72 * elapsed) * (1 - elapsed / 0.2) ** 2)
        if dy:
            clip = dst.get_clip()
            dst.set_clip(clip.clip((0, 100, dst.get_width(), dst.get_height())))
            dst.scroll(dy=dy)
            dst.set_clip(clip)

    def exit_frame(self, dst, elapsed):
        if self.clear:
            self._impact(dst, elapsed)
            x, y, g = self.clear
            portal_light(dst, x, y, g, self.t + elapsed * 60, min(1, elapsed / 0.4))

    def pit_frame(self, dst, elapsed):
        if not self.pit or elapsed >= 0.5:
            return
        self._impact(dst, elapsed)
        x, g = self.pit
        edge = VIEWPORT_H if g > 0 else 0
        u = elapsed * 2
        light(dst, x, edge - g * 11, 27, 80, (248, 101, 24), 0.62 * (1 - u))
        for k in range(15):
            xx = x - 16 + k * 13 % 32
            yy = edge - g * (37 + k % 6 * 18) * 4 * u * (1 - u)
            polygon(
                dst,
                (255, 194, 114) if k % 2 else (255, 121, 68),
                1 - u,
                [(xx - 2, yy + 9 * g), (xx, yy - 5 * g), (xx + 2, yy), (xx, yy + 5 * g)],
            )
