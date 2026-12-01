"""Pixel-art Pygame renderer (540x300 virtual buffer scaled 2x) with object animations."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from ai2dgame.engine.models import FloorPhase, HazardPhase, Rect, SpikeState, WorldEvent, WorldState
from ai2dgame.ui.character import CharacterRenderer
from ai2dgame.ui.pixel_art import (
    PIXEL_SCALE,
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
    build_saw_frames,
    draw_pixel_brick_rect,
    draw_pixel_panel,
)
from ai2dgame.ui.screens import GameFlowController, LevelCardMeta, ScreenMode
from ai2dgame.ui.themes import LevelTheme, get_theme


@dataclass(slots=True)
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: int
    color: tuple[int, int, int]


@dataclass(slots=True)
class AmbientMote:
    x: float
    y: float
    speed_y: float
    phase: float


def _v(val: float) -> int:
    """Convert world pixel value into virtual 540x300 pixel coordinate."""
    return int(round(val / PIXEL_SCALE))


def _v_rect(rect: Rect, wx: int = 0, wy: int = 0) -> tuple[int, int, int, int]:
    return (
        _v(rect.x) + wx,
        _v(rect.y) + wy,
        max(1, _v(rect.width)),
        max(1, _v(rect.height)),
    )


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


class PygameRenderer:
    """Renders crisp 2x pixel-art platforming, object animations, and pixel UI screens."""

    def __init__(
        self,
        width: int,
        height: int,
        title: str = "TrustIssues",
        headless_surface: bool = False,
    ) -> None:
        import pygame

        self.pygame = pygame
        pygame.init()
        self.width = width
        self.height = height
        self.headless_surface = headless_surface
        self.canvas = pygame.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT))
        if headless_surface:
            self.screen = pygame.Surface((width, height))
        else:
            self.screen = pygame.display.set_mode((width, height))
            pygame.display.set_caption(title)

        # Crisp un-antialiased fonts rendered onto 540x300 (doubled cleanly to 1080x600)
        self.font_xs = pygame.font.SysFont("consolas", 8)
        self.font_sm = pygame.font.SysFont("consolas", 9)
        self.font = pygame.font.SysFont("consolas", 10, bold=True)
        self.title_font = pygame.font.SysFont("consolas", 14, bold=True)
        self.hero_font = pygame.font.SysFont("consolas", 26, bold=True)

        self.debug_enabled = False
        self.particles: list[Particle] = []
        self.shake_timer = 0.0
        self.shake_intensity = 0.0
        self.rng = random.Random(42)
        self.character = CharacterRenderer()
        self.anim_time = 0.0

        # Per-entity UI animation caches (purely visual, never touches WorldState)
        self._spike_ext: dict[str, float] = {}
        self._stair_ext: dict[str, float] = {}
        self._floor_drop: dict[str, float] = {}
        self._hidden_pop: dict[str, float] = {}
        self._revealed_fakes: set[str] = set()
        self._saw_cache: dict[tuple[str, int], tuple[object, object]] = {}

        self.ambient_motes = [
            AmbientMote(
                x=self.rng.uniform(0.0, float(VIRTUAL_WIDTH)),
                y=self.rng.uniform(0.0, float(VIRTUAL_HEIGHT)),
                speed_y=self.rng.uniform(5.0, 14.0),
                phase=self.rng.uniform(0.0, 6.28),
            )
            for _ in range(24)
        ]

    def toggle_debug(self) -> None:
        self.debug_enabled = not self.debug_enabled

    def reset_visuals(self) -> None:
        """Reset transient character trails, particles, and per-object visual timers."""
        self.character.reset()
        self.particles.clear()
        self.shake_timer = 0.0
        self._spike_ext.clear()
        self._stair_ext.clear()
        self._floor_drop.clear()
        self._hidden_pop.clear()
        self._revealed_fakes.clear()

    def _render_text(self, font, text: str, color: tuple[int, int, int]):
        # Disable antialiasing for crisp pixel-art lettering
        return font.render(text, False, color)

    def ingest_events(self, events: list[WorldEvent]) -> None:
        """Spawn pixel particle bursts and screen shake on world events."""
        for ev in events:
            if ev.kind == "death":
                self.shake_timer = 0.22
                self.shake_intensity = 5.0
                self._spawn_burst(ev.x, ev.y, count=24, speed=140.0, color=(244, 88, 98), size=2)
            elif ev.kind == "slam":
                self.shake_timer = 0.14
                self.shake_intensity = 3.0
                self._spawn_burst(ev.x, ev.y, count=10, speed=85.0, color=(205, 194, 178), size=2)
            elif ev.kind in ("jump", "land"):
                self._spawn_burst(ev.x, ev.y, count=5, speed=48.0, color=(215, 222, 235), size=1)
            elif ev.kind == "goal":
                self._spawn_burst(ev.x, ev.y, count=28, speed=150.0, color=(92, 232, 152), size=2)
            elif ev.kind == "door_bait":
                self.shake_timer = 0.12
                self.shake_intensity = 2.5
                self._spawn_burst(ev.x, ev.y, count=14, speed=95.0, color=(255, 206, 86), size=2)

    def _spawn_burst(
        self,
        world_x: float,
        world_y: float,
        count: int,
        speed: float,
        color: tuple[int, int, int],
        size: int,
    ) -> None:
        vx0 = world_x / PIXEL_SCALE
        vy0 = world_y / PIXEL_SCALE
        for _ in range(count):
            ang = self.rng.uniform(0.0, 2.0 * math.pi)
            spd = self.rng.uniform(0.25 * speed, speed)
            life = self.rng.uniform(0.18, 0.45)
            self.particles.append(
                Particle(
                    x=vx0,
                    y=vy0,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 22.0,
                    life=life,
                    max_life=life,
                    size=size,
                    color=color,
                )
            )

    def _update_effects(self, dt: float) -> tuple[int, int]:
        self.anim_time += dt
        alive_particles: list[Particle] = []
        for p in self.particles:
            p.life -= dt
            if p.life > 0.0:
                p.vy += 240.0 * dt
                p.x += p.vx * dt
                p.y += p.vy * dt
                alive_particles.append(p)
        self.particles = alive_particles

        for mote in self.ambient_motes:
            mote.y -= mote.speed_y * dt
            mote.x += math.sin(mote.phase + mote.y * 0.04) * 4.0 * dt
            if mote.y < -2.0:
                mote.y = float(VIRTUAL_HEIGHT + 2)
                mote.x = self.rng.uniform(0.0, float(VIRTUAL_WIDTH))

        if self.shake_timer > 0.0:
            self.shake_timer = max(0.0, self.shake_timer - dt)
            mag = self.shake_intensity * (self.shake_timer / 0.22)
            return int(self.rng.uniform(-mag, mag)), int(self.rng.uniform(-mag, mag))
        return 0, 0

    def _draw_background(self, theme: LevelTheme, cam_x: float, cam_y: float) -> None:
        pg = self.pygame
        bands = 15
        band_h = math.ceil(VIRTUAL_HEIGHT / bands)
        for i in range(bands):
            color = _lerp_color(theme.bg_top, theme.bg_bottom, i / max(1, bands - 1))
            pg.draw.rect(self.canvas, color, (0, i * band_h, VIRTUAL_WIDTH, band_h))

        far_shift = int((cam_x / PIXEL_SCALE) * 0.18) % 120
        for px in range(-far_shift - 120, VIRTUAL_WIDTH + 120, 120):
            pg.draw.rect(self.canvas, theme.pillar_far, (px, 0, 28, VIRTUAL_HEIGHT))

        near_shift = int((cam_x / PIXEL_SCALE) * 0.35) % 170
        for px in range(-near_shift - 170, VIRTUAL_WIDTH + 170, 170):
            pg.draw.rect(self.canvas, theme.pillar_near, (px + 46, 36, 22, VIRTUAL_HEIGHT - 36))

        gx0 = -_v(cam_x) % 24
        gy0 = -_v(cam_y) % 24
        for gx in range(gx0, VIRTUAL_WIDTH, 24):
            pg.draw.line(self.canvas, theme.grid_line, (gx, 0), (gx, VIRTUAL_HEIGHT))
        for gy in range(gy0, VIRTUAL_HEIGHT, 24):
            pg.draw.line(self.canvas, theme.grid_line, (0, gy), (VIRTUAL_WIDTH, gy))

        for mote in self.ambient_motes:
            pg.draw.rect(self.canvas, theme.dust_color, (int(mote.x), int(mote.y), 1, 1))

    def _draw_spike(self, spike: SpikeState, theme: LevelTheme, dt: float, wx: int, wy: int) -> None:
        pg = self.pygame
        sx, sy, sw, sh = _v_rect(spike.rect, wx, wy)

        target = 0.0
        if spike.phase == HazardPhase.WARNING:
            target = 0.45
        elif spike.phase == HazardPhase.ACTIVE:
            target = 1.0
        cur = self._spike_ext.get(spike.entity_id, target)
        speed = 14.0 if spike.phase == HazardPhase.ACTIVE else 8.0
        cur += (target - cur) * min(1.0, speed * dt)
        if abs(target - cur) < 0.03:
            cur = target
        self._spike_ext[spike.entity_id] = cur

        # Base slot with pulsing pixel LED when idle/warning
        led_blink = int(self.anim_time * 8) % 2 == 0
        led_col = theme.spike_warning if (spike.phase == HazardPhase.WARNING and led_blink) else theme.spike_active
        if spike.direction == "up":
            pg.draw.rect(self.canvas, theme.spike_metal, (sx, sy + sh - 2, sw, 2))
            if cur <= 0.05:
                pg.draw.rect(self.canvas, led_col, (sx + sw // 2 - 1, sy + sh - 2, 2, 1))
                return
        elif spike.direction == "down":
            pg.draw.rect(self.canvas, theme.spike_metal, (sx, sy, sw, 2))
            if cur <= 0.05:
                pg.draw.rect(self.canvas, led_col, (sx + sw // 2 - 1, sy, 2, 1))
                return
        elif spike.direction == "left":
            pg.draw.rect(self.canvas, theme.spike_metal, (sx + sw - 2, sy, 2, sh))
            if cur <= 0.05:
                return
        else:
            pg.draw.rect(self.canvas, theme.spike_metal, (sx, sy, 2, sh))
            if cur <= 0.05:
                return

        jitter = self.rng.randint(-1, 1) if spike.phase == HazardPhase.WARNING else 0
        color = theme.spike_warning if spike.phase == HazardPhase.WARNING else theme.spike_active
        highlight = theme.spike_highlight if spike.phase == HazardPhase.ACTIVE else theme.spike_warning
        teeth = max(2, (sw if spike.direction in ("up", "down") else sh) // 7)

        if spike.direction in ("up", "down"):
            step = sw / teeth
            for i in range(teeth):
                x0 = int(sx + i * step)
                x1 = int(sx + (i + 1) * step)
                xm = (x0 + x1) // 2
                if spike.direction == "up":
                    yb = sy + sh
                    yt = int(yb - sh * cur) + jitter
                else:
                    yb = sy
                    yt = int(yb + sh * cur) + jitter
                pg.draw.polygon(self.canvas, color, [(x0, yb), (xm, yt), (x1, yb)])
                pg.draw.line(self.canvas, highlight, (x0, yb), (xm, yt))
        else:
            step = sh / teeth
            for i in range(teeth):
                y0 = int(sy + i * step)
                y1 = int(sy + (i + 1) * step)
                ym = (y0 + y1) // 2
                if spike.direction == "left":
                    xb = sx + sw
                    xt = int(xb - sw * cur) + jitter
                else:
                    xb = sx
                    xt = int(xb + sw * cur) + jitter
                pg.draw.polygon(self.canvas, color, [(xb, y0), (xt, ym), (xb, y1)])
                pg.draw.line(self.canvas, highlight, (xb, y0), (xt, ym))

    def _draw_world(
        self,
        world: WorldState,
        theme: LevelTheme,
        dt: float,
        wx: int,
        wy: int,
        predicted_pos: tuple[float, float] | None,
        rejected_reasons: list[str] | None,
    ) -> None:
        pg = self.pygame

        # Animated checkpoints (waving banner cloth + lantern glow)
        for cp in world.checkpoints:
            cx = _v(cp.rect.center_x) + wx
            top_y = _v(cp.rect.y) + wy
            bot_y = _v(cp.rect.bottom) + wy
            col = theme.checkpoint_lit if cp.activated else theme.checkpoint_idle
            pg.draw.line(self.canvas, col, (cx, bot_y), (cx, top_y), 2)
            wave = 1 if math.sin(self.anim_time * 7.0 + cx * 0.1) > 0 else 0
            pg.draw.rect(self.canvas, col, (cx + 1, top_y + 1, 7, 4))
            pg.draw.rect(self.canvas, col, (cx + 5, top_y + 1 + wave, 4, 3))
            if cp.activated:
                flicker = int(self.anim_time * 12) % 2
                pg.draw.rect(self.canvas, (255, 240, 150), (cx - 1, top_y - 2 - flicker, 3, 2))

        # Animated Exit Door archway with shimmering portal core
        door = world.goal
        pulse = 2 if door.pending_anchor_idx is not None and int(self.anim_time * 20) % 2 == 0 else 0
        dx, dy, dw, dh = _v_rect(door.rect, wx + pulse, wy)
        pg.draw.rect(self.canvas, theme.solid_outline, (dx - 2, dy - 2, dw + 4, dh + 2))
        pg.draw.rect(self.canvas, theme.door_inner, (dx, dy, dw, dh))
        # Animated vertical shimmer scanlines inside portal
        shim_y = int((self.anim_time * 24) % max(4, dh - 6))
        pg.draw.rect(self.canvas, theme.door_glow, (dx + 3, dy + 3 + shim_y, max(2, dw - 6), 2))
        pg.draw.rect(self.canvas, theme.door_frame, (dx, dy, dw, dh), 1)
        pg.draw.rect(self.canvas, (255, 232, 130), (dx + dw - 5, dy + dh // 2, 2, 2))

        # Static brick terrain
        for solid in world.static_solids:
            sx, sy, sw, sh = _v_rect(solid, wx, wy)
            if sx + sw < -10 or sx > VIRTUAL_WIDTH + 10:
                continue
            draw_pixel_brick_rect(pg, self.canvas, sx, sy, sw, sh, theme)

        # Fake / troll blocks with shatter particles & bounce pop
        for fb in world.fake_blocks:
            fx, fy, fw, fh = _v_rect(fb.rect, wx, wy)
            if fb.kind == "passable":
                if not fb.revealed:
                    draw_pixel_brick_rect(pg, self.canvas, fx, fy, fw, fh, theme)
                else:
                    if fb.entity_id not in self._revealed_fakes:
                        self._revealed_fakes.add(fb.entity_id)
                        self._spawn_burst(fb.rect.center_x, fb.rect.center_y, 12, 70.0, theme.solid_top, 2)
                    pg.draw.rect(self.canvas, theme.solid_top, (fx, fy, fw, fh), 1)
            elif fb.kind == "hidden" and fb.revealed:
                pop = self._hidden_pop.get(fb.entity_id, 4.0)
                pop = max(0.0, pop - 24.0 * dt)
                self._hidden_pop[fb.entity_id] = pop
                by = fy - int(round(pop))
                pg.draw.rect(self.canvas, (52, 36, 20), (fx - 1, by - 1, fw + 2, fh + 2))
                pg.draw.rect(self.canvas, (236, 178, 72), (fx, by, fw, fh))
                pg.draw.rect(self.canvas, (255, 224, 132), (fx, by, fw, 2))
                mark = self._render_text(self.font_sm, "!", (42, 26, 12))
                self.canvas.blit(mark, (fx + fw // 2 - mark.get_width() // 2, by + fh // 2 - mark.get_height() // 2))

        # Collapsible & sliding floors with animated cracks, drops, and gear ticks
        for floor in world.floors:
            fx, fy, fw, fh = _v_rect(floor.rect, wx, wy)
            if floor.phase == FloorPhase.OPEN and floor.slide_dx == 0.0:
                drop_y = self._floor_drop.get(floor.entity_id, 0.0)
                if drop_y < 18.0:
                    drop_y += 95.0 * dt
                    self._floor_drop[floor.entity_id] = drop_y
                    pg.draw.rect(self.canvas, theme.floor_fill, (fx, fy + int(drop_y), fw, max(2, fh // 2)))
                bx, by, bw, bh = _v_rect(floor.base_rect, wx, wy)
                pg.draw.rect(self.canvas, theme.grid_line, (bx, by, bw, bh), 1)
                continue

            self._floor_drop[floor.entity_id] = 0.0
            jitter = self.rng.randint(-1, 1) if floor.phase == FloorPhase.WARNING else 0
            fill = theme.floor_warning if floor.phase == FloorPhase.WARNING else theme.floor_fill
            pg.draw.rect(self.canvas, fill, (fx + jitter, fy, fw, fh))
            pg.draw.rect(self.canvas, theme.floor_trim, (fx + jitter, fy, fw, 2))
            pg.draw.rect(self.canvas, theme.solid_outline, (fx + jitter, fy, fw, fh), 1)
            # Rivets / sliding gear pips
            gear_col = (255, 226, 128) if (floor.slide_dx != 0.0 and floor.phase != FloorPhase.SOLID) else theme.floor_trim
            pg.draw.rect(self.canvas, gear_col, (fx + jitter + 3, fy + 4, 2, 2))
            pg.draw.rect(self.canvas, gear_col, (fx + jitter + fw - 5, fy + 4, 2, 2))
            if floor.phase == FloorPhase.WARNING:
                pg.draw.line(self.canvas, (36, 20, 18), (fx + fw // 2 - 2, fy + 1), (fx + fw // 2 + 2, fy + fh - 1))
                if int(self.anim_time * 30) % 3 == 0:
                    self._spawn_burst(floor.rect.center_x, floor.rect.bottom, 1, 22.0, theme.floor_trim, 1)

        # Manipulator slamming walls with directional warning chevrons
        for wall in world.walls:
            wx_pos, wy_pos, ww, wh = _v_rect(wall.rect, wx, wy)
            fill = theme.wall_warning if wall.phase == HazardPhase.WARNING else theme.wall_fill
            pg.draw.rect(self.canvas, fill, (wx_pos, wy_pos, ww, wh))
            for sy in range(wy_pos + 4, wy_pos + wh - 2, 7):
                pg.draw.line(self.canvas, theme.wall_stripe, (wx_pos + 2, sy), (wx_pos + ww - 3, sy - 3), 2)
            pg.draw.rect(self.canvas, theme.wall_outline, (wx_pos, wy_pos, ww, wh), 1)
            if wall.phase == HazardPhase.WARNING and int(self.anim_time * 12) % 2 == 0:
                dir_y = 1 if wall.target_offset_y >= 0 else -1
                ay = (wy_pos + wh + 3) if dir_y > 0 else (wy_pos - 6)
                ax = wx_pos + ww // 2
                pg.draw.polygon(
                    self.canvas,
                    theme.wall_warning,
                    [(ax - 4, ay), (ax + 4, ay), (ax, ay + 4 * dir_y)],
                )

        # Moving platforms with rail and thruster flame pips
        for plat in world.platforms:
            px, py, pw, ph = _v_rect(plat.rect, wx, wy)
            rail_y = py + ph // 2
            min_vx = _v(plat.min_x) + wx
            max_vx = _v(plat.max_x) + wx
            pg.draw.line(self.canvas, theme.platform_rail, (min_vx, rail_y), (max_vx, rail_y))
            pg.draw.rect(self.canvas, theme.platform_rail, (min_vx - 1, rail_y - 2, 2, 4))
            pg.draw.rect(self.canvas, theme.platform_rail, (max_vx - 1, rail_y - 2, 2, 4))
            pg.draw.rect(self.canvas, theme.platform_fill, (px, py, pw, ph))
            pg.draw.rect(self.canvas, theme.platform_highlight, (px + 1, py + 1, max(2, pw - 2), 2))
            pg.draw.rect(self.canvas, theme.solid_outline, (px, py, pw, ph), 1)
            thrust = 2 + (int(self.anim_time * 18) % 2)
            pg.draw.rect(self.canvas, (142, 232, 255), (px + 4, py + ph, 3, thrust))
            pg.draw.rect(self.canvas, (142, 232, 255), (px + pw - 7, py + ph, 3, thrust))

        # Reconfigurable stairs with smooth telescoping extension animation
        for stair in world.stairs:
            sx, sy, sw, sh = _v_rect(stair.rect, wx, wy)
            target_ext = 1.0 if stair.extended else 0.0
            cur_ext = self._stair_ext.get(stair.entity_id, target_ext)
            cur_ext += (target_ext - cur_ext) * min(1.0, 12.0 * dt)
            if abs(target_ext - cur_ext) < 0.03:
                cur_ext = target_ext
            self._stair_ext[stair.entity_id] = cur_ext

            pg.draw.rect(self.canvas, theme.grid_line, (sx, sy, sw, sh), 1)
            vis_w = int(round(sw * cur_ext))
            if vis_w >= 2:
                col = theme.spike_warning if stair.pending_extended is not None else theme.stair_fill
                pg.draw.rect(self.canvas, col, (sx, sy, vis_w, sh))
                pg.draw.rect(self.canvas, theme.stair_outline, (sx, sy, vis_w, sh), 1)

        # Spikes
        for spike in world.spikes:
            self._draw_spike(spike, theme, dt, wx, wy)

        # Pixel Sawblades (alternating crisp pixel tooth frames)
        for saw in world.saws:
            pg.draw.line(
                self.canvas,
                theme.platform_rail,
                (_v(saw.start_x) + wx, _v(saw.start_y) + wy),
                (_v(saw.end_x) + wx, _v(saw.end_y) + wy),
            )
            vr = max(4, _v(saw.radius))
            cache_key = (theme.key, vr)
            if cache_key not in self._saw_cache:
                self._saw_cache[cache_key] = build_saw_frames(pg, vr, theme)
            frame_idx = int(saw.angle_deg // 30) % 2
            saw_surf = self._saw_cache[cache_key][frame_idx]
            cx = _v(saw.x) + wx - saw_surf.get_width() // 2  # type: ignore[attr-defined]
            cy = _v(saw.y) + wy - saw_surf.get_height() // 2  # type: ignore[attr-defined]
            self.canvas.blit(saw_surf, (cx, cy))  # type: ignore[arg-type]

        # Pixel-art Player + Particles
        self.character.draw(pg, self.canvas, world, dt, wx, wy)
        for p in self.particles:
            pg.draw.rect(self.canvas, p.color, (int(p.x) + wx, int(p.y) + wy, p.size, p.size))

        # Debug vectors (only when F1 enabled)
        if self.debug_enabled and predicted_pos is not None:
            px, py = _v(predicted_pos[0]) + wx, _v(predicted_pos[1]) + wy
            pg.draw.rect(self.canvas, (88, 235, 255), (px - 3, py - 3, 6, 6), 1)
            pg.draw.line(
                self.canvas,
                (88, 235, 255),
                (_v(world.player.rect.center_x) + wx, _v(world.player.rect.center_y) + wy),
                (px, py),
            )
        if self.debug_enabled:
            dbg = (
                f"DBG pos=({world.player.rect.x:.0f},{world.player.rect.y:.0f}) "
                f"vel=({world.player.vx:.0f},{world.player.vy:.0f}) g={world.player.on_ground}"
            )
            self.canvas.blit(self._render_text(self.font_xs, dbg, (124, 226, 246)), (8, 28))
            if rejected_reasons:
                rej = self._render_text(self.font_xs, f"Fair: {rejected_reasons[0]}", (255, 178, 108))
                self.canvas.blit(rej, (8, 38))

    def _draw_hud_bar(self, world: WorldState, theme: LevelTheme, level_num: int, total_levels: int) -> None:
        draw_pixel_panel(
            self.pygame,
            self.canvas,
            6,
            5,
            VIRTUAL_WIDTH - 12,
            18,
            bg=(14, 16, 24),
            border=theme.hud_accent,
        )
        left_txt = f"L{level_num}/{total_levels}: {world.level_name} | Deaths:{world.deaths} | {world.elapsed_time:.1f}s"
        self.canvas.blit(self._render_text(self.font_sm, left_txt, (234, 238, 246)), (12, 9))

        right_txt = "[Esc]Pause [R]Retry [F1]Dbg"
        rs = self._render_text(self.font_xs, right_txt, (176, 186, 206))
        self.canvas.blit(rs, (VIRTUAL_WIDTH - rs.get_width() - 12, 10))

        if world.last_taunt and not world.player.alive:
            taunt = self._render_text(self.font, world.last_taunt, theme.hud_accent)
            cw = taunt.get_width() + 20
            cx = VIRTUAL_WIDTH // 2 - cw // 2
            draw_pixel_panel(self.pygame, self.canvas, cx, 30, cw, 20, (16, 14, 22), theme.hud_accent)
            self.canvas.blit(taunt, (cx + 10, 35))

    def _draw_center_modal(self, title: str, lines: list[str], accent: tuple[int, int, int]) -> None:
        pg = self.pygame
        dim = pg.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT), pg.SRCALPHA)
        dim.fill((8, 10, 16, 170))
        self.canvas.blit(dim, (0, 0))

        bw, bh = 300, 68 + len(lines) * 18
        bx = VIRTUAL_WIDTH // 2 - bw // 2
        by = VIRTUAL_HEIGHT // 2 - bh // 2
        draw_pixel_panel(pg, self.canvas, bx, by, bw, bh, (22, 24, 36), accent, highlight=(240, 244, 255))

        ts = self._render_text(self.title_font, title, accent)
        self.canvas.blit(ts, (VIRTUAL_WIDTH // 2 - ts.get_width() // 2, by + 12))
        for i, line in enumerate(lines):
            ls = self._render_text(self.font_sm, line, (226, 232, 242))
            self.canvas.blit(ls, (VIRTUAL_WIDTH // 2 - ls.get_width() // 2, by + 40 + i * 18))

    def _draw_title_screen(self, theme: LevelTheme, total_levels: int) -> None:
        pg = self.pygame
        dim = pg.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT), pg.SRCALPHA)
        dim.fill((12, 13, 22, 175))
        self.canvas.blit(dim, (0, 0))

        shadow = self._render_text(self.hero_font, "TRUST ISSUES", (14, 12, 18))
        title = self._render_text(self.hero_font, "TRUST ISSUES", theme.hud_accent)
        tx = VIRTUAL_WIDTH // 2 - title.get_width() // 2
        self.canvas.blit(shadow, (tx + 2, 66))
        self.canvas.blit(title, (tx, 64))

        sub = self._render_text(self.font, "AI-Driven 2D Ragebait Platformer", (226, 232, 246))
        self.canvas.blit(sub, (VIRTUAL_WIDTH // 2 - sub.get_width() // 2, 98))

        cw, ch = 280, 96
        cx = VIRTUAL_WIDTH // 2 - cw // 2
        cy = 128
        draw_pixel_panel(pg, self.canvas, cx, cy, cw, ch, (22, 24, 36), theme.hud_accent)

        opts = [
            ("[Enter / Space] Start Campaign", theme.checkpoint_lit),
            (f"[L] Select Level (1 - {total_levels})", (224, 230, 244)),
            ("[A/D or Arrows] Move | [Space] Jump", (176, 186, 206)),
            ("[Q] Quit", (176, 186, 206)),
        ]
        for idx, (text, color) in enumerate(opts):
            surf = self._render_text(self.font_sm, text, color)
            self.canvas.blit(surf, (cx + 18, cy + 14 + idx * 19))

    def _draw_level_select(
        self,
        flow: GameFlowController,
        level_cards: list[LevelCardMeta],
    ) -> None:
        pg = self.pygame
        dim = pg.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT), pg.SRCALPHA)
        dim.fill((12, 14, 22, 195))
        self.canvas.blit(dim, (0, 0))

        header = self._render_text(self.title_font, "SELECT LEVEL", (242, 208, 112))
        self.canvas.blit(header, (VIRTUAL_WIDTH // 2 - header.get_width() // 2, 20))

        cols = min(3, max(1, len(level_cards)))
        card_w, card_h = 158, 76
        gap_x, gap_y = 14, 14
        total_w = cols * card_w + (cols - 1) * gap_x
        start_x = VIRTUAL_WIDTH // 2 - total_w // 2
        start_y = 54

        for idx, meta in enumerate(level_cards):
            row = idx // cols
            col = idx % cols
            cx = start_x + col * (card_w + gap_x)
            cy = start_y + row * (card_h + gap_y)
            card_theme = get_theme(meta.theme)
            selected = idx == flow.selected_index
            st = flow.stats[idx] if idx < len(flow.stats) else None

            bg = (34, 38, 56) if selected else (22, 24, 36)
            border = card_theme.hud_accent if selected else (72, 78, 102)
            draw_pixel_panel(pg, self.canvas, cx, cy, card_w, card_h, bg, border)
            pg.draw.rect(self.canvas, card_theme.hud_accent, (cx + 6, cy + 7, 4, 16))

            short_name = meta.name.split(" - ", 1)[-1] if " - " in meta.name else meta.name
            title_txt = short_name if len(short_name) <= 22 else short_name[:19].rstrip() + "..."
            self.canvas.blit(self._render_text(self.font_sm, f"{idx + 1}. {title_txt}", (238, 242, 250)), (cx + 14, cy + 8))

            sub_txt = meta.subtitle if len(meta.subtitle) <= 26 else meta.subtitle[:23].rstrip() + "..."
            self.canvas.blit(self._render_text(self.font_xs, sub_txt, (172, 182, 202)), (cx + 14, cy + 24))
            self.canvas.blit(self._render_text(self.font_xs, f"Theme: {card_theme.display_name}", card_theme.hud_accent), (cx + 14, cy + 40))

            if st and st.cleared and st.best_time is not None:
                stat_txt = f"CLEARED ({st.best_time:.1f}s)"
                stat_col = (106, 236, 158)
            else:
                stat_txt = "NOT CLEARED"
                stat_col = (146, 154, 174)
            self.canvas.blit(self._render_text(self.font_xs, stat_txt, stat_col), (cx + 14, cy + 56))

        hint = self._render_text(
            self.font_sm,
            "[Left/Right] Choose   [Enter / Space] Play   [Esc] Back",
            (206, 214, 232),
        )
        self.canvas.blit(hint, (VIRTUAL_WIDTH // 2 - hint.get_width() // 2, VIRTUAL_HEIGHT - 26))

    def draw(
        self,
        world: WorldState,
        dt: float = 1.0 / 60.0,
        predicted_pos: tuple[float, float] | None = None,
        rejected_reasons: list[str] | None = None,
        campaign_complete: bool = False,
        flow: GameFlowController | None = None,
        level_cards: list[LevelCardMeta] | None = None,
    ) -> None:
        pg = self.pygame
        ox, oy = self._update_effects(dt)
        wx = ox - _v(world.camera.x)
        wy = oy - _v(world.camera.y)
        theme = get_theme(world.theme)

        self._draw_background(theme, world.camera.x, world.camera.y)
        self._draw_world(world, theme, dt, wx, wy, predicted_pos, rejected_reasons)

        mode = flow.mode if flow is not None else (ScreenMode.VICTORY if campaign_complete else ScreenMode.PLAYING)
        total_levels = len(flow.levels) if flow is not None and flow.levels else 1
        level_num = (flow.active_index + 1) if flow is not None else 1

        if mode in (ScreenMode.PLAYING, ScreenMode.PAUSED, ScreenMode.LEVEL_CLEAR):
            self._draw_hud_bar(world, theme, level_num, total_levels)

        if mode == ScreenMode.TITLE:
            self._draw_title_screen(theme, total_levels)
        elif mode == ScreenMode.LEVEL_SELECT and flow is not None and level_cards is not None:
            self._draw_level_select(flow, level_cards)
        elif mode == ScreenMode.PAUSED:
            self._draw_center_modal(
                "PAUSED",
                [
                    "[Esc] Resume",
                    "[R] Restart Level",
                    "[L] Level Select",
                    "[T] Title Screen",
                ],
                theme.hud_accent,
            )
        elif mode == ScreenMode.LEVEL_CLEAR and flow is not None:
            self._draw_center_modal(
                f"LEVEL {level_num} CLEARED",
                [
                    f"Time: {flow.last_clear_time:.2f}s  |  Deaths: {flow.last_clear_deaths}",
                    "[Enter / Space] Next Level",
                    "[R] Replay Level  |  [L] Level Select",
                ],
                (106, 236, 158),
            )
        elif mode == ScreenMode.VICTORY:
            total_deaths = flow.total_deaths if flow is not None else world.deaths
            total_time = flow.total_time if flow is not None else world.elapsed_time
            self._draw_center_modal(
                "ALL LEVELS CLEARED",
                [
                    f"Total Time: {total_time:.2f}s  |  Total Deaths: {total_deaths}",
                    "[Enter / Space] Play Again from Level 01",
                    "[L] Level Select  |  [Esc] Title Screen",
                ],
                (112, 242, 164),
            )

        # Nearest-neighbor 2x upscale onto display surface for razor-sharp pixels
        pg.transform.scale(self.canvas, (self.width, self.height), self.screen)
        if not self.headless_surface:
            pg.display.flip()

    def close(self) -> None:
        self.pygame.quit()
