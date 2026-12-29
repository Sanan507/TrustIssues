"""Vault effects. All timing is visual, with no simulation RNG or physics writes."""

import math
from functools import lru_cache
from math import copysign, cos, sin

import pygame

from .entities.player import PLAYER_HEIGHT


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


@lru_cache(maxsize=128)
def soft(w, h, color):
    s = pygame.Surface((2 * w, 2 * h), pygame.SRCALPHA)
    for i in range(20, 0, -1):
        a = i / 20
        pygame.draw.ellipse(
            s,
            (*color, round(255 * (1 - a * a) ** 2)),
            s.get_rect().inflate(round((a - 1) * 2 * w), round((a - 1) * 2 * h)),
        )
    return s


def shade(dst, x, y, w, h, opacity, color=(28, 18, 15)):
    w, h = max(1, round(w)), max(1, round(h))
    s = soft(w, h, color)
    s.set_alpha(max(0, min(255, round(opacity))))
    dst.blit(s, (round(x) - w, round(y) - h))


def support(dst, solids, x, y, g):
    surfaces = []
    for rect, _ in solids:
        h = rect.top if g > 0 else rect.bottom
        dist = (h - y) * g
        if -1 <= dist < 165 and rect.left - 21 < x < rect.right + 21:
            surfaces.append((dist, h, rect))
    direct = [s for s in surfaces if s[2].left - 5 <= x <= s[2].right + 5]
    if not direct:
        return
    dist, h, _ = min(direct, key=lambda r: r[0])
    fade = max(0, 1 - dist / 165)
    clip = dst.get_clip()
    for _, top, r in surfaces:
        if abs(top - h) > 0.5:
            continue
        dst.set_clip(clip.clip((round(r.left), round(h if g > 0 else h - 10), round(r.w), 10)))
        shade(dst, x, h + g * 2, 19 + dist * 0.046, 5 + dist * 0.022, 172 * fade)
        if dist < 8:
            shade(dst, x, h + g, 13, 3, 165 * (1 - dist / 8))
    dst.set_clip(clip)


INK = (40, 39, 42)
HONEY = (240, 159, 38)
LIT = (255, 222, 114)


def dust(dst, x, y, g, age, force, drift):
    # One silhouette for each displaced cloud. It spreads first, then breaks up.
    u = age / 22
    if u >= 1:
        return
    for side in (-1, 1):
        if force < 0.4 and side * drift < 0:
            continue
        scale = (0.55 + min(1, force) * 0.54) * (0.38 + 0.62 * min(1, u * 6)) * (1 - u**2)
        if force < 0.4:
            scale *= 0.56
        img = pygame.Surface((48, 32), pygame.SRCALPHA)
        lumps = [(-9, 2, 5), (-2, 0, 8), (6, 1, 6), (12, 3, 4)]
        for border, color in [(1, (115, 79, 55)), (0, (206, 161, 113))]:
            for j, (dx, dy, rad) in enumerate(lumps):
                r = round(rad * scale)
                if r < 1:
                    continue
                cx = round(23 + side * dx * (scale + u * 0.78))
                cy = round(17 + g * (dy * scale - 8 * u * (j % 2)))
                pygame.draw.ellipse(
                    img,
                    color,
                    (
                        cx - r - border,
                        cy - r - border,
                        2 * r + 2 * border + 1,
                        round(1.55 * r) + 2 * border + 1,
                    ),
                )
        for j, (dx, dy, rad) in enumerate(lumps):
            r = round(rad * scale)
            if r > 1:
                cx = round(23 + side * dx * (scale + u * 0.78))
                cy = round(17 + g * (dy * scale - 8 * u * (j % 2)))
                pygame.draw.ellipse(
                    img, (255, 229, 181), (cx - r, cy - r if g == 1 else cy - 1, 2 * r, r + 1)
                )
        img.set_alpha(round(224 * (1 - u**1.4)))
        reach = 5 + (10 + force * 20) * u * (2 - u)
        dst.blit(img, (round(x + side * reach + drift * u - 23), round(y - g * (4 + u * 9) - 17)))


def coat(dst, p, dash, t):
    if not dash or p.is_dead:
        return
    start, x, direction, g = dash
    age = t - start
    if not 0 <= age < 13:
        return
    width = min(66, (p.position.x - x) * direction - 4) * min(1, (13 - age) / 5)
    if width < 7:
        return
    # Motion follows the yellow coat and the teal goggles, ending at the actual start point.
    top = p.position.y - (29 if g > 0 else 17)
    base = p.position.x - 7 * direction

    def draw(c, pts, opacity=1):
        polygon(dst, c, opacity, [(base - direction * a * width, top + g * b) for a, b in pts])

    draw(
        INK,
        [(0, -2), (0.36, 0), (0.93, -3), (0.64, 3), (0.77, 5), (0.39, 7), (0.54, 11), (0.21, 10), (0, 13)],
    )
    draw(
        HONEY, [(0, -1), (0.35, 1), (0.84, -1), (0.57, 3), (0.7, 5), (0.32, 6), (0.45, 9), (0.2, 9), (0, 11)]
    )
    draw(LIT, [(0, -1), (0.35, 1), (0.84, -1), (0.44, 3), (0.12, 3)])
    draw((154, 77, 29), [(0, 6), (0.45, 9), (0.21, 8), (0, 11)])
    draw((255, 239, 182), [(0.55, 9), (0.77, 8), (0.62, 10)], 0.93)
    draw((140, 231, 221), [(0, -10), (0.22, -10), (0.69, -13), (0.25, -8)], 0.8)
    draw((255, 244, 200), [(0.7, -7), (1, -9), (0.81, -6)], 0.88)


def mechanism(dst, wall, r):
    dx, dy = wall.move_offset.x, wall.move_offset.y
    if wall.state in ("SHIFTED", "MOVING_HOME"):
        dx, dy = -dx, -dy
    if not dx and not dy:
        return
    if wall.state == "SHIFTED" and wall.auto_return_delay <= 0:
        return
    axis = (0, 1 if dy > 0 else -1) if abs(dy) >= abs(dx) else (1 if dx > 0 else -1, 0)
    x, y = round(r.left + r.w / 2), round(r.top + min(25, r.h * 0.62))
    pygame.draw.circle(dst, (106, 111, 107), (x, y + 1), 9)
    pygame.draw.circle(dst, (21, 28, 34), (x, y), 9)
    pygame.draw.circle(dst, (78, 76, 62), (x, y), 8, 1)
    chrome = (249, 180, 65) if wall.state != "SHIFTED" else (169, 142, 91)

    def coords(a, b):
        return (x + axis[0] * a - axis[1] * b, y + axis[1] * a + axis[0] * b)

    for i in (0, 4):
        pygame.draw.lines(dst, chrome, False, [coords(i - 3, -4), coords(i, 0), coords(i - 3, 4)], 2)


def portal(dst, x, y, g, t, v=0):
    f = 0.5 + 0.5 * sin(t * 0.052)
    # Reflected light pools on the stone sill and inner door lining.
    light(dst, x, y - g * 24, 45 + v * 22, 53 + v * 25, (11, 156, 105), 0.16 + 0.055 * f + v * 0.25)
    light(dst, x, y + g * 4, 51, 10, (14, 214, 139), 0.32 + 0.07 * f)
    for s in [-1, 1]:
        light(dst, x + 22 * s, y - 19 * g, 6, 22, (30, 182, 112), 0.28)
    for j in range(4):
        u = (t / 96 + 0.38 * j) % 1
        px = x + sin(u * 4 + j * 7) * (17 + j * 2)
        py = y - g * (3 + u * 55)
        shade(dst, px, py, 2, 2, 145 * sin(u * 3.14), (197, 255, 209))


class VaultEffects:
    def __init__(self):
        self.t = 0.0
        self.reset()

    def reset(self):
        self.chips = []
        self.puffs = []
        self.last = None
        self.pickups = []
        self.dash = None
        self.pit = None
        self.clear = None
        self.contacts = {}

    def start_dash(self, pos, direction, gravity):
        self.dash = (self.t, pos.x, direction, gravity)

    def jump(self, pos, gravity, speed):
        self.puffs.append((self.t, pos.x, pos.y, gravity, 0.68, -speed * 0.035))

    def land(self, pos, gravity, speed):
        self.puffs.append((self.t, pos.x, pos.y, gravity, min(1.3, speed / 430), 0))

    def collect(self, gear):
        self.pickups.append((self.t, gear.position.x, gear.position.y, gear.already_banked))

    def update(self, dt, walls, floors):
        self.t += dt * 60
        self.chips = [v for v in self.chips if self.t - v[0] < 21]
        self.puffs = [v for v in self.puffs if self.t - v[0] < 26]
        self.pickups = [b for b in self.pickups if self.t - b[0] < 17]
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
                self.chips.append((self.t, x, y))

    def track(self, p):
        if p.is_dead or not p.on_floor or abs(p.velocity.x) < 75:
            self.last = None
        elif self.last is None or abs(p.position.x - self.last) >= 50:
            self.last = p.position.x
            direction = copysign(1, p.velocity.x)
            self.puffs.append(
                (self.t, self.last - direction * 6, p.position.y, p.gravity_dir, 0.32, -direction * 14)
            )

    def render(self, dst, d):
        p, gears, portals = d.player, d.golden_gears, d.exit_portals
        solids = d._collect_solid_rects()
        for portal_obj in portals:
            if not self.clear or self.clear[:2] != (portal_obj.position.x, portal_obj.position.y):
                portal(
                    dst,
                    portal_obj.position.x,
                    portal_obj.position.y,
                    -1 if portal_obj.is_inverted else 1,
                    self.t,
                )
        for wall in d.walls:
            if not wall.visible or wall.state not in ("MOVING", "MOVING_HOME", "SHIFTED", "TELEGRAPH"):
                continue
            r = wall.solid_rect
            x, y = round(r.left), round(r.top)
            if wall.state == "TELEGRAPH":
                # Only mark the seams during the game's existing warning window.
                for edge in (x, x + round(r.w) - 1):
                    pygame.draw.line(dst, (86, 46, 26), (edge, y), (edge, y + 10), 2)
                    light(dst, edge, y + 2, 7, 6, (255, 119, 19), 0.45)
                continue
            # Contact shadow lands on the visible floor, never across gaps.
            for tile, obj in solids:
                if obj is wall or not r.top + 4 < tile.top <= r.bottom:
                    continue
                if abs(tile.left - r.right) < 1:
                    clip = dst.get_clip()
                    dst.set_clip(clip.clip((round(tile.left), round(tile.top), round(tile.w), 10)))
                    shade(dst, r.right, tile.top + 3, 28, 11, 162)
                    dst.set_clip(clip)
            for xx in (x + 2, x + round(r.w) - 4):
                pygame.draw.line(dst, (22, 27, 30), (xx, y + 12), (xx, round(r.bottom) - 2), 2)
                pygame.draw.line(dst, (119, 111, 86), (xx + 1, y + 12), (xx + 1, round(r.bottom) - 3))
                pygame.draw.circle(dst, (54, 40, 26), (xx, y + 6), 2)
                pygame.draw.circle(dst, (218, 178, 92), (xx, y + 5), 1)
            mechanism(dst, wall, r)
        if not p.is_dead:
            g = p.gravity_dir
            support(dst, solids, p.position.x, p.position.y - (PLAYER_HEIGHT if g < 0 else 0), g)
        for t, x, y, g, force, drift in self.puffs:
            dust(dst, x, y - (PLAYER_HEIGHT if g < 0 else 0), g, self.t - t, force, drift)
        for t, x, y in self.chips:
            u = (self.t - t) / 21
            for k in range(4):
                xx = x + (-1 if k % 2 else 1) * (4 + k * 5) * u
                yy = y - (23 + k * 8) * u + 64 * u * u
                polygon(
                    dst,
                    (189, 144, 87),
                    1 - u,
                    [(xx - 1, yy), (xx + 1.7, yy - 1), (xx + 1, yy + 1.7), (xx - 1, yy + 1)],
                )
        for gear in gears:
            if gear.visible and not gear.collected:
                xx = gear.position.x
                yy = gear.position.y + sin(gear._time * 3.4) * 5
                strength = max(0, cos(gear._time * 3 + xx)) ** 10
                light(dst, xx - 8, yy - 10, 10, 6, (255, 212, 126), 0.45 * strength)
        coat(dst, p, self.dash, self.t)
        for t, x, y, banked in self.pickups:
            u = (self.t - t) / 17
            if u >= 1:
                continue
            # A small metal glint follows the pickup into the hand.
            px = x + (p.position.x - x) * u**1.9
            py = y + (p.position.y - 28 - y) * u - 19 * p.gravity_dir * 4 * u * (1 - u)
            size = max(2, round(36 * (1 - u**1.6) * (1 + 0.18 * sin(6.28 * u))))
            icon = d.assets.get_scaled("sprites/golden_gear.png", size, size)
            if banked:
                icon = d.assets.tint_surface(icon, (209, 240, 255, 165))
            icon = pygame.transform.rotate(icon, -95 * u * p._facing)
            if u < 0.55:
                for j in range(3):
                    angle = -2.9 + j * 0.58
                    radius = size * 0.52 + 4 + u * 9

                    def tick(a, dist):
                        return (px + cos(a) * dist, py + sin(a) * dist * p.gravity_dir)

                    polygon(
                        dst,
                        (255, 238, 175),
                        1 - (u / 0.55) ** 3,
                        [tick(angle - 0.07, radius), tick(angle, radius + 9 - j), tick(angle + 0.07, radius)],
                    )
            dst.blit(icon, icon.get_rect(center=(round(px), round(py))))
            light(dst, px, py, 15, 13, (156, 220, 245) if banked else (255, 184, 59), 0.47 * (1 - u))

    def exit_frame(self, dst, elapsed):
        if self.clear:
            portal(dst, *self.clear, self.t + elapsed * 60, min(1, elapsed / 0.4))

    def pit_frame(self, dst, elapsed):
        if self.pit:
            x, g = self.pit
            dust(dst, x, dst.get_height() if g > 0 else 0, g, elapsed * 48, 1.2, 0)
