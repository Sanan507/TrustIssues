"""Expressive Level Devil-inspired Pygame renderer with particles, screen shake, and AI HUD."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from ai2dgame.engine.models import FloorPhase, HazardPhase, Rect, SpikeState, WorldEvent, WorldState


@dataclass(slots=True)
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    color: tuple[int, int, int]


def _to_pg_rect(pygame_mod, rect: Rect, ox: int = 0, oy: int = 0):
    return pygame_mod.Rect(int(rect.x) + ox, int(rect.y) + oy, int(rect.width), int(rect.height))


class PygameRenderer:
    """Renders the platformer world, Level Devil feedback, particles, and AI debug HUD."""

    def __init__(self, width: int, height: int, title: str = "TrustIssues — AI 2D Ragebait") -> None:
        import pygame

        self.pygame = pygame
        pygame.init()
        self.width = width
        self.height = height
        self.screen = pygame.display.set_mode((width, height))
        pygame.display.set_caption(title)
        self.font = pygame.font.SysFont("consolas", 15)
        self.title_font = pygame.font.SysFont("consolas", 20, bold=True)
        self.debug_enabled = True
        self.particles: list[Particle] = []
        self.shake_timer = 0.0
        self.shake_intensity = 0.0
        self.rng = random.Random(42)

    def toggle_debug(self) -> None:
        self.debug_enabled = not self.debug_enabled

    def ingest_events(self, events: list[WorldEvent]) -> None:
        """Spawn particles and camera shake in response to simulation events."""
        for ev in events:
            if ev.kind == "death":
                self.shake_timer = 0.22
                self.shake_intensity = 8.0
                self._spawn_burst(ev.x, ev.y, count=24, speed=240.0, color=(244, 88, 98), size=5.0)
            elif ev.kind == "slam":
                self.shake_timer = 0.14
                self.shake_intensity = 4.5
                self._spawn_burst(ev.x, ev.y, count=10, speed=120.0, color=(190, 180, 165), size=3.5)
            elif ev.kind in ("jump", "land"):
                self._spawn_burst(ev.x, ev.y, count=6, speed=75.0, color=(215, 222, 235), size=3.0)
            elif ev.kind == "goal":
                self._spawn_burst(ev.x, ev.y, count=30, speed=260.0, color=(92, 232, 152), size=5.0)
            elif ev.kind == "door_bait":
                self.shake_timer = 0.12
                self.shake_intensity = 4.0
                self._spawn_burst(ev.x, ev.y, count=14, speed=150.0, color=(255, 206, 86), size=4.0)

    def _spawn_burst(
        self,
        x: float,
        y: float,
        count: int,
        speed: float,
        color: tuple[int, int, int],
        size: float,
    ) -> None:
        for _ in range(count):
            ang = self.rng.uniform(0.0, 2.0 * math.pi)
            spd = self.rng.uniform(0.25 * speed, speed)
            life = self.rng.uniform(0.18, 0.45)
            self.particles.append(
                Particle(
                    x=x,
                    y=y,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd - 35.0,
                    life=life,
                    max_life=life,
                    size=size,
                    color=color,
                )
            )

    def _update_effects(self, dt: float) -> tuple[int, int]:
        alive_particles: list[Particle] = []
        for p in self.particles:
            p.life -= dt
            if p.life > 0.0:
                p.vy += 420.0 * dt
                p.x += p.vx * dt
                p.y += p.vy * dt
                alive_particles.append(p)
        self.particles = alive_particles

        if self.shake_timer > 0.0:
            self.shake_timer = max(0.0, self.shake_timer - dt)
            mag = self.shake_intensity * (self.shake_timer / 0.22)
            return int(self.rng.uniform(-mag, mag)), int(self.rng.uniform(-mag, mag))
        return 0, 0

    def _draw_spike(self, spike: SpikeState, ox: int, oy: int) -> None:
        pg = self.pygame
        r = spike.rect
        if spike.phase == HazardPhase.IDLE:
            # Subtle warning slot outline so observant players spot potential traps
            slot = pg.Rect(int(r.x) + ox, int(r.bottom - 4) + oy, int(r.width), 4)
            pg.draw.rect(self.screen, (88, 66, 74), slot)
            return

        color = (255, 198, 66) if spike.phase == HazardPhase.WARNING else (244, 68, 86)
        height_scale = 0.45 if spike.phase == HazardPhase.WARNING else 1.0
        teeth = max(2, int(r.width // 14))
        step = r.width / teeth

        for i in range(teeth):
            x0 = r.x + i * step + ox
            x1 = x0 + step
            xm = 0.5 * (x0 + x1)
            if spike.direction == "up":
                y_base = r.bottom + oy
                y_tip = r.bottom - r.height * height_scale + oy
                pts = [(x0, y_base), (xm, y_tip), (x1, y_base)]
            elif spike.direction == "down":
                y_base = r.y + oy
                y_tip = r.y + r.height * height_scale + oy
                pts = [(x0, y_base), (xm, y_tip), (x1, y_base)]
            elif spike.direction == "left":
                pts = [(r.right + ox, r.y + oy), (r.right - r.width * height_scale + ox, r.center_y + oy), (r.right + ox, r.bottom + oy)]
            else:
                pts = [(r.x + ox, r.y + oy), (r.x + r.width * height_scale + ox, r.center_y + oy), (r.x + ox, r.bottom + oy)]
            pg.draw.polygon(self.screen, color, pts)

    def _draw_player(self, world: WorldState, ox: int, oy: int) -> None:
        pg = self.pygame
        player = world.player
        if not player.alive:
            return

        r = player.rect
        draw_w = max(12.0, r.width * player.squash_x)
        draw_h = max(16.0, r.height * player.squash_y)
        draw_x = r.center_x - draw_w * 0.5 + ox
        draw_y = r.bottom - draw_h + oy
        body_rect = pg.Rect(int(draw_x), int(draw_y), int(draw_w), int(draw_h))

        # Body & outline
        pg.draw.rect(self.screen, (242, 245, 252), body_rect, border_radius=5)
        pg.draw.rect(self.screen, (36, 42, 58), body_rect, width=2, border_radius=5)

        # Expressive headband accent
        band_y = int(draw_y + 7)
        pg.draw.rect(self.screen, (238, 92, 92), (int(draw_x + 2), band_y, int(draw_w - 4), 4))
        tail_x = int(draw_x - player.facing * 6)
        tail_wave = int(math.sin(world.elapsed_time * 16.0) * 2)
        pg.draw.line(
            self.screen,
            (238, 92, 92),
            (int(draw_x + (2 if player.facing > 0 else draw_w - 2)), band_y + 2),
            (tail_x, band_y + 4 + tail_wave),
            3,
        )

        # Directional eyes
        eye_offset_x = player.facing * 3
        eye_y = int(draw_y + 16)
        left_eye_x = int(draw_x + draw_w * 0.35 + eye_offset_x)
        right_eye_x = int(draw_x + draw_w * 0.68 + eye_offset_x)
        pg.draw.circle(self.screen, (24, 28, 38), (left_eye_x, eye_y), 3)
        pg.draw.circle(self.screen, (24, 28, 38), (right_eye_x, eye_y), 3)

    def draw(
        self,
        world: WorldState,
        dt: float = 1.0 / 60.0,
        predicted_pos: tuple[float, float] | None = None,
        rejected_reasons: list[str] | None = None,
        campaign_complete: bool = False,
    ) -> None:
        pg = self.pygame
        ox, oy = self._update_effects(dt)
        wx = ox - int(world.camera.x)
        wy = oy - int(world.camera.y)

        # Parallax-like background grid
        self.screen.fill((25, 24, 34))
        grid_offset_x = wx % 40
        grid_offset_y = wy % 40
        for gx in range(grid_offset_x - 40, self.width + 40, 40):
            pg.draw.line(self.screen, (32, 31, 44), (gx, 0), (gx, self.height))
        for gy in range(grid_offset_y - 40, self.height + 40, 40):
            pg.draw.line(self.screen, (32, 31, 44), (0, gy), (self.width, gy))

        # Checkpoints
        for cp in world.checkpoints:
            pole_color = (98, 224, 152) if cp.activated else (130, 138, 160)
            pg.draw.line(
                self.screen,
                pole_color,
                (int(cp.rect.center_x) + wx, int(cp.rect.bottom) + wy),
                (int(cp.rect.center_x) + wx, int(cp.rect.y) + wy),
                3,
            )
            pg.draw.polygon(
                self.screen,
                pole_color,
                [
                    (int(cp.rect.center_x) + wx, int(cp.rect.y) + wy),
                    (int(cp.rect.center_x + 16) + wx, int(cp.rect.y + 7) + wy),
                    (int(cp.rect.center_x) + wx, int(cp.rect.y + 14) + wy),
                ],
            )

        # Exit Door (Goal)
        door = world.goal
        door_pulse = 12 if door.pending_anchor_idx is not None and int(world.elapsed_time * 24) % 2 == 0 else 0
        door_rect = _to_pg_rect(pg, door.rect, wx + door_pulse // 4, wy)
        pg.draw.rect(self.screen, (52, 182, 118), door_rect, border_radius=6)
        pg.draw.rect(self.screen, (180, 250, 206), door_rect, width=2, border_radius=6)
        pg.draw.circle(self.screen, (255, 232, 130), (door_rect.right - 9, door_rect.centery), 3)

        # Static solids (warm slate blocks with top highlight)
        for solid in world.static_solids:
            sr = _to_pg_rect(pg, solid, wx, wy)
            pg.draw.rect(self.screen, (68, 72, 92), sr)
            pg.draw.line(self.screen, (108, 114, 142), sr.topleft, sr.topright, 2)

        # Fake / troll blocks
        for fb in world.fake_blocks:
            fbr = _to_pg_rect(pg, fb.rect, wx, wy)
            if fb.kind == "passable":
                if not fb.revealed:
                    pg.draw.rect(self.screen, (68, 72, 92), fbr)
                    pg.draw.line(self.screen, (108, 114, 142), fbr.topleft, fbr.topright, 2)
                else:
                    pg.draw.rect(self.screen, (92, 86, 112), fbr, width=1)
            elif fb.kind == "hidden" and fb.revealed:
                pg.draw.rect(self.screen, (232, 174, 72), fbr, border_radius=3)
                pg.draw.rect(self.screen, (48, 36, 24), fbr, width=2, border_radius=3)

        # Collapsible / sliding floors
        for floor in world.floors:
            if floor.phase == FloorPhase.OPEN and floor.slide_dx == 0.0:
                outline = _to_pg_rect(pg, floor.base_rect, wx, wy)
                pg.draw.rect(self.screen, (62, 54, 68), outline, width=1)
                continue
            jitter = self.rng.randint(-2, 2) if floor.phase == FloorPhase.WARNING else 0
            fr = _to_pg_rect(pg, floor.rect, wx + jitter, wy)
            color = (224, 152, 72) if floor.phase == FloorPhase.WARNING else (112, 96, 108)
            pg.draw.rect(self.screen, color, fr)
            pg.draw.line(self.screen, (240, 210, 160), fr.topleft, fr.topright, 2)
            if floor.phase == FloorPhase.WARNING:
                pg.draw.line(self.screen, (40, 24, 24), fr.midtop, fr.midbottom, 2)

        # Manipulator walls
        for wall in world.walls:
            wr = _to_pg_rect(pg, wall.rect, wx, wy)
            color = (255, 192, 68) if wall.phase == HazardPhase.WARNING else (178, 84, 198)
            pg.draw.rect(self.screen, color, wr)
            pg.draw.rect(self.screen, (235, 180, 245), wr, width=2)

        # Moving platforms
        for plat in world.platforms:
            pr = _to_pg_rect(pg, plat.rect, wx, wy)
            pg.draw.rect(self.screen, (78, 158, 245), pr, border_radius=4)
            pg.draw.line(self.screen, (186, 224, 255), pr.topleft, pr.topright, 2)

        # Stairs
        for stair in world.stairs:
            sr = _to_pg_rect(pg, stair.rect, wx, wy)
            if stair.pending_extended is not None:
                pg.draw.rect(self.screen, (255, 198, 66), sr, width=2)
            elif stair.extended:
                pg.draw.rect(self.screen, (226, 178, 78), sr, border_radius=2)
            else:
                pg.draw.rect(self.screen, (62, 64, 78), sr, width=1)

        # Spikes
        for spike in world.spikes:
            self._draw_spike(spike, wx, wy)

        # Sawblades
        for saw in world.saws:
            pg.draw.line(
                self.screen,
                (64, 66, 82),
                (int(saw.start_x) + wx, int(saw.start_y) + wy),
                (int(saw.end_x) + wx, int(saw.end_y) + wy),
                2,
            )
            cx, cy = int(saw.x) + wx, int(saw.y) + wy
            pg.draw.circle(self.screen, (228, 76, 94), (cx, cy), int(saw.radius))
            for k in range(6):
                a = math.radians(saw.angle_deg + k * 60)
                tx = cx + int(math.cos(a) * (saw.radius + 4))
                ty = cy + int(math.sin(a) * (saw.radius + 4))
                pg.draw.line(self.screen, (250, 210, 215), (cx, cy), (tx, ty), 2)
            pg.draw.circle(self.screen, (42, 42, 54), (cx, cy), 5)

        # Player & particles
        self._draw_player(world, wx, wy)
        for p in self.particles:
            alpha_scale = max(0.2, p.life / p.max_life)
            pg.draw.circle(self.screen, p.color, (int(p.x) + wx, int(p.y) + wy), max(1, int(p.size * alpha_scale)))

        # Top HUD
        hud = f"{world.level_name}   |   Deaths: {world.deaths}   |   Attempt: {world.attempts}   |   [F1] Debug   [R] Retry"
        self.screen.blit(self.font.render(hud, True, (228, 232, 242)), (14, 10))
        if world.last_taunt and not world.player.alive:
            taunt_surf = self.title_font.render(world.last_taunt, True, (255, 198, 92))
            self.screen.blit(taunt_surf, (self.width // 2 - taunt_surf.get_width() // 2, 48))

        if campaign_complete:
            banner = self.title_font.render(
                "CAMPAIGN CLEARED! Press [Enter] to replay from Level 01",
                True,
                (112, 242, 164),
            )
            self.screen.blit(banner, (self.width // 2 - banner.get_width() // 2, self.height // 2 - 20))

        # AI Debug overlay
        if self.debug_enabled:
            if predicted_pos is not None:
                px, py = int(predicted_pos[0]) + wx, int(predicted_pos[1]) + wy
                pg.draw.circle(self.screen, (88, 235, 255), (px, py), 7, 2)
                pg.draw.line(
                    self.screen,
                    (88, 235, 255),
                    (int(world.player.rect.center_x) + wx, int(world.player.rect.center_y) + wy),
                    (px, py),
                    1,
                )
            dbg = (
                f"AI DEBUG: pos=({world.player.rect.x:.0f},{world.player.rect.y:.0f}) "
                f"cam=({world.camera.x:.0f},{world.camera.y:.0f}) "
                f"vel=({world.player.vx:.0f},{world.player.vy:.0f}) ground={world.player.on_ground}"
            )
            self.screen.blit(self.font.render(dbg, True, (118, 224, 245)), (14, 32))
            if rejected_reasons:
                rej = self.font.render(f"Fairness filter: {rejected_reasons[0]}", True, (255, 174, 104))
                self.screen.blit(rej, (14, 52))

        pg.display.flip()

    def close(self) -> None:
        self.pygame.quit()
