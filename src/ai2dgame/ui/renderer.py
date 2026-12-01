"""Atmospheric Pygame renderer with themed terrain, character animation, and full UI screens."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from ai2dgame.engine.models import FloorPhase, HazardPhase, Rect, SpikeState, WorldEvent, WorldState
from ai2dgame.ui.character import CharacterRenderer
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
    size: float
    color: tuple[int, int, int]


@dataclass(slots=True)
class AmbientMote:
    x: float
    y: float
    speed_y: float
    phase: float
    radius: int


def _to_pg_rect(pygame_mod, rect: Rect, ox: int = 0, oy: int = 0):
    return pygame_mod.Rect(int(rect.x) + ox, int(rect.y) + oy, int(rect.width), int(rect.height))


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


class PygameRenderer:
    """Renders the themed platformer world, animated character, overlays, and AI debug HUD."""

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
        if headless_surface:
            self.screen = pygame.Surface((width, height))
        else:
            self.screen = pygame.display.set_mode((width, height))
            pygame.display.set_caption(title)

        self.font_sm = pygame.font.SysFont("consolas", 13)
        self.font = pygame.font.SysFont("consolas", 15)
        self.title_font = pygame.font.SysFont("consolas", 22, bold=True)
        self.hero_font = pygame.font.SysFont("consolas", 46, bold=True)
        self.debug_enabled = False
        self.particles: list[Particle] = []
        self.shake_timer = 0.0
        self.shake_intensity = 0.0
        self.rng = random.Random(42)
        self.character = CharacterRenderer()
        self.ambient_motes = [
            AmbientMote(
                x=self.rng.uniform(0.0, float(width)),
                y=self.rng.uniform(0.0, float(height)),
                speed_y=self.rng.uniform(8.0, 22.0),
                phase=self.rng.uniform(0.0, 6.28),
                radius=self.rng.choice((1, 1, 2)),
            )
            for _ in range(28)
        ]

    def toggle_debug(self) -> None:
        self.debug_enabled = not self.debug_enabled

    def reset_visuals(self) -> None:
        """Reset transient character trails and screen effects."""
        self.character.reset()
        self.particles.clear()
        self.shake_timer = 0.0

    def ingest_events(self, events: list[WorldEvent]) -> None:
        """Spawn particles and camera shake in response to simulation events."""
        for ev in events:
            if ev.kind == "death":
                self.shake_timer = 0.22
                self.shake_intensity = 8.0
                self._spawn_burst(ev.x, ev.y, count=26, speed=250.0, color=(244, 88, 98), size=5.0)
            elif ev.kind == "slam":
                self.shake_timer = 0.14
                self.shake_intensity = 4.5
                self._spawn_burst(ev.x, ev.y, count=12, speed=130.0, color=(205, 194, 178), size=3.5)
            elif ev.kind in ("jump", "land"):
                self._spawn_burst(ev.x, ev.y, count=6, speed=75.0, color=(215, 222, 235), size=3.0)
            elif ev.kind == "goal":
                self._spawn_burst(ev.x, ev.y, count=32, speed=260.0, color=(92, 232, 152), size=5.0)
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

        for mote in self.ambient_motes:
            mote.y -= mote.speed_y * dt
            mote.x += math.sin(mote.phase + mote.y * 0.02) * 8.0 * dt
            if mote.y < -4.0:
                mote.y = float(self.height + 4)
                mote.x = self.rng.uniform(0.0, float(self.width))

        if self.shake_timer > 0.0:
            self.shake_timer = max(0.0, self.shake_timer - dt)
            mag = self.shake_intensity * (self.shake_timer / 0.22)
            return int(self.rng.uniform(-mag, mag)), int(self.rng.uniform(-mag, mag))
        return 0, 0

    def _draw_background(self, theme: LevelTheme, cam_x: float, cam_y: float) -> None:
        pg = self.pygame
        bands = 16
        band_h = math.ceil(self.height / bands)
        for i in range(bands):
            color = _lerp_color(theme.bg_top, theme.bg_bottom, i / max(1, bands - 1))
            pg.draw.rect(self.screen, color, (0, i * band_h, self.width, band_h))

        # Far parallax pillars
        far_shift = int(cam_x * 0.18) % 220
        for px in range(-far_shift - 220, self.width + 220, 220):
            pg.draw.rect(self.screen, theme.pillar_far, (px, 0, 56, self.height))

        # Near parallax pillars with arch cutouts
        near_shift = int(cam_x * 0.35) % 320
        for px in range(-near_shift - 320, self.width + 320, 320):
            pg.draw.rect(self.screen, theme.pillar_near, (px + 90, 70, 44, self.height - 70))

        # Subtle background grid
        gx0 = -int(cam_x) % 48
        gy0 = -int(cam_y) % 48
        for gx in range(gx0, self.width, 48):
            pg.draw.line(self.screen, theme.grid_line, (gx, 0), (gx, self.height))
        for gy in range(gy0, self.height, 48):
            pg.draw.line(self.screen, theme.grid_line, (0, gy), (self.width, gy))

        # Ambient dust motes
        for mote in self.ambient_motes:
            pg.draw.circle(self.screen, theme.dust_color, (int(mote.x), int(mote.y)), mote.radius)

    def _draw_solid_block(self, rect: Rect, theme: LevelTheme, wx: int, wy: int) -> None:
        pg = self.pygame
        sr = _to_pg_rect(pg, rect, wx, wy)
        if sr.right < -20 or sr.left > self.width + 20:
            return
        pg.draw.rect(self.screen, theme.solid_fill, sr)
        # Inner bottom/right bevel shadow
        if sr.height >= 12:
            pg.draw.rect(self.screen, theme.solid_shadow, (sr.x, sr.bottom - 5, sr.width, 5))
        # Top cap trim
        pg.draw.rect(self.screen, theme.solid_top, (sr.x, sr.y, sr.width, min(5, sr.height)))
        # Brick seam lines
        row_h = 24
        for row_idx, ry in enumerate(range(sr.y + row_h, sr.bottom - 4, row_h)):
            pg.draw.line(self.screen, theme.solid_seam, (sr.x + 2, ry), (sr.right - 2, ry), 1)
            offset = 24 if row_idx % 2 == 0 else 0
            for vx in range(sr.x + offset + 24, sr.right - 6, 48):
                y_top = max(sr.y + 5, ry - row_h)
                pg.draw.line(self.screen, theme.solid_seam, (vx, y_top), (vx, ry), 1)
        pg.draw.rect(self.screen, theme.solid_outline, sr, width=2)

    def _draw_spike(self, spike: SpikeState, theme: LevelTheme, wx: int, wy: int) -> None:
        pg = self.pygame
        r = spike.rect
        if spike.phase == HazardPhase.IDLE:
            if spike.direction == "up":
                slot = pg.Rect(int(r.x) + wx, int(r.bottom - 4) + wy, int(r.width), 4)
            elif spike.direction == "down":
                slot = pg.Rect(int(r.x) + wx, int(r.y) + wy, int(r.width), 4)
            elif spike.direction == "left":
                slot = pg.Rect(int(r.right - 4) + wx, int(r.y) + wy, 4, int(r.height))
            else:
                slot = pg.Rect(int(r.x) + wx, int(r.y) + wy, 4, int(r.height))
            pg.draw.rect(self.screen, theme.spike_metal, slot)
            return

        color = theme.spike_warning if spike.phase == HazardPhase.WARNING else theme.spike_active
        highlight = theme.spike_highlight if spike.phase == HazardPhase.ACTIVE else theme.spike_warning
        height_scale = 0.48 if spike.phase == HazardPhase.WARNING else 1.0
        teeth = max(2, int((r.width if spike.direction in ("up", "down") else r.height) // 14))

        if spike.direction in ("up", "down"):
            step = r.width / teeth
            for i in range(teeth):
                x0 = r.x + i * step + wx
                x1 = x0 + step
                xm = 0.5 * (x0 + x1)
                if spike.direction == "up":
                    yb = r.bottom + wy
                    yt = r.bottom - r.height * height_scale + wy
                else:
                    yb = r.y + wy
                    yt = r.y + r.height * height_scale + wy
                pg.draw.polygon(self.screen, color, [(x0, yb), (xm, yt), (x1, yb)])
                pg.draw.line(self.screen, highlight, (x0 + 1, yb), (xm, yt), 1)
        else:
            step = r.height / teeth
            for i in range(teeth):
                y0 = r.y + i * step + wy
                y1 = y0 + step
                ym = 0.5 * (y0 + y1)
                if spike.direction == "left":
                    xb = r.right + wx
                    xt = r.right - r.width * height_scale + wx
                else:
                    xb = r.x + wx
                    xt = r.x + r.width * height_scale + wx
                pg.draw.polygon(self.screen, color, [(xb, y0), (xt, ym), (xb, y1)])
                pg.draw.line(self.screen, highlight, (xb, y0 + 1), (xt, ym), 1)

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

        # Checkpoints (lantern posts)
        for cp in world.checkpoints:
            cx = int(cp.rect.center_x) + wx
            top_y = int(cp.rect.y) + wy
            bot_y = int(cp.rect.bottom) + wy
            pole_color = theme.checkpoint_lit if cp.activated else theme.checkpoint_idle
            pg.draw.line(self.screen, pole_color, (cx, bot_y), (cx, top_y), 3)
            pg.draw.polygon(
                self.screen,
                pole_color,
                [(cx, top_y), (cx + 18, top_y + 7), (cx, top_y + 15)],
            )
            if cp.activated:
                glow = pg.Surface((32, 32), pg.SRCALPHA)
                pg.draw.circle(glow, (*theme.checkpoint_lit, 70), (16, 16), 14)
                self.screen.blit(glow, (cx - 16, top_y - 8))

        # Exit Door archway
        door = world.goal
        door_pulse = 12 if door.pending_anchor_idx is not None and int(world.elapsed_time * 24) % 2 == 0 else 0
        door_rect = _to_pg_rect(pg, door.rect, wx + door_pulse // 4, wy)
        glow_surf = pg.Surface((door_rect.width + 20, door_rect.height + 20), pg.SRCALPHA)
        pg.draw.rect(glow_surf, (*theme.door_glow, 48), glow_surf.get_rect(), border_radius=12)
        self.screen.blit(glow_surf, (door_rect.x - 10, door_rect.y - 10))
        pg.draw.rect(self.screen, theme.door_inner, door_rect, border_radius=8)
        pg.draw.rect(self.screen, theme.door_frame, door_rect, width=3, border_radius=8)
        pg.draw.rect(
            self.screen,
            theme.door_glow,
            (door_rect.x + 6, door_rect.y + 8, max(6, door_rect.width - 12), max(8, door_rect.height - 14)),
            width=1,
            border_radius=5,
        )
        pg.draw.circle(self.screen, (255, 232, 130), (door_rect.right - 9, door_rect.centery), 3)

        # Static terrain blocks
        for solid in world.static_solids:
            self._draw_solid_block(solid, theme, wx, wy)

        # Fake / troll blocks
        for fb in world.fake_blocks:
            fbr = _to_pg_rect(pg, fb.rect, wx, wy)
            if fb.kind == "passable":
                if not fb.revealed:
                    self._draw_solid_block(fb.rect, theme, wx, wy)
                else:
                    pg.draw.rect(self.screen, theme.solid_top, fbr, width=1)
            elif fb.kind == "hidden" and fb.revealed:
                pg.draw.rect(self.screen, (236, 178, 72), fbr, border_radius=4)
                pg.draw.rect(self.screen, (52, 36, 20), fbr, width=2, border_radius=4)
                mark = self.font.render("!", True, (42, 26, 12))
                self.screen.blit(mark, (fbr.centerx - mark.get_width() // 2, fbr.centery - mark.get_height() // 2))

        # Collapsible / sliding floors
        for floor in world.floors:
            if floor.phase == FloorPhase.OPEN and floor.slide_dx == 0.0:
                outline = _to_pg_rect(pg, floor.base_rect, wx, wy)
                pg.draw.rect(self.screen, theme.grid_line, outline, width=1)
                continue
            jitter = self.rng.randint(-2, 2) if floor.phase == FloorPhase.WARNING else 0
            fr = _to_pg_rect(pg, floor.rect, wx + jitter, wy)
            fill = theme.floor_warning if floor.phase == FloorPhase.WARNING else theme.floor_fill
            pg.draw.rect(self.screen, fill, fr)
            pg.draw.rect(self.screen, theme.floor_trim, (fr.x, fr.y, fr.width, 3))
            pg.draw.rect(self.screen, theme.solid_outline, fr, width=2)
            # Corner rivets
            pg.draw.circle(self.screen, theme.floor_trim, (fr.x + 6, fr.y + 8), 2)
            pg.draw.circle(self.screen, theme.floor_trim, (fr.right - 6, fr.y + 8), 2)
            if floor.phase == FloorPhase.WARNING:
                pg.draw.line(self.screen, (38, 22, 20), (fr.centerx - 4, fr.y + 3), (fr.centerx + 3, fr.bottom - 2), 2)

        # Manipulator walls with hazard stripes
        for wall in world.walls:
            wr = _to_pg_rect(pg, wall.rect, wx, wy)
            fill = theme.wall_warning if wall.phase == HazardPhase.WARNING else theme.wall_fill
            pg.draw.rect(self.screen, fill, wr)
            for sy in range(wr.y + 8, wr.bottom - 4, 14):
                pg.draw.line(self.screen, theme.wall_stripe, (wr.x + 3, sy), (wr.right - 3, sy - 6), 3)
            pg.draw.rect(self.screen, theme.wall_outline, wr, width=2)

        # Moving platforms + rails
        for plat in world.platforms:
            rail_y = int(plat.rect.center_y) + wy
            pg.draw.line(
                self.screen,
                theme.platform_rail,
                (int(plat.min_x) + wx, rail_y),
                (int(plat.max_x) + wx, rail_y),
                2,
            )
            pg.draw.circle(self.screen, theme.platform_rail, (int(plat.min_x) + wx, rail_y), 3)
            pg.draw.circle(self.screen, theme.platform_rail, (int(plat.max_x) + wx, rail_y), 3)
            pr = _to_pg_rect(pg, plat.rect, wx, wy)
            pg.draw.rect(self.screen, theme.platform_fill, pr, border_radius=5)
            pg.draw.rect(self.screen, theme.platform_highlight, (pr.x + 3, pr.y + 2, max(4, pr.width - 6), 3), border_radius=2)
            pg.draw.rect(self.screen, theme.solid_outline, pr, width=2, border_radius=5)

        # Stairs
        for stair in world.stairs:
            sr = _to_pg_rect(pg, stair.rect, wx, wy)
            if stair.pending_extended is not None:
                pg.draw.rect(self.screen, theme.spike_warning, sr, width=2, border_radius=2)
            elif stair.extended:
                pg.draw.rect(self.screen, theme.stair_fill, sr, border_radius=3)
                pg.draw.rect(self.screen, theme.stair_outline, sr, width=2, border_radius=3)
            else:
                pg.draw.rect(self.screen, theme.grid_line, sr, width=1, border_radius=2)

        # Spikes
        for spike in world.spikes:
            self._draw_spike(spike, theme, wx, wy)

        # Sawblades
        for saw in world.saws:
            pg.draw.line(
                self.screen,
                theme.platform_rail,
                (int(saw.start_x) + wx, int(saw.start_y) + wy),
                (int(saw.end_x) + wx, int(saw.end_y) + wy),
                2,
            )
            cx, cy = int(saw.x) + wx, int(saw.y) + wy
            for k in range(8):
                a = math.radians(saw.angle_deg + k * 45)
                a2 = math.radians(saw.angle_deg + k * 45 + 18)
                tip = (cx + int(math.cos(a) * (saw.radius + 5)), cy + int(math.sin(a) * (saw.radius + 5)))
                base1 = (cx + int(math.cos(a2) * (saw.radius - 2)), cy + int(math.sin(a2) * (saw.radius - 2)))
                base2 = (cx + int(math.cos(a - 0.3) * (saw.radius - 2)), cy + int(math.sin(a - 0.3) * (saw.radius - 2)))
                pg.draw.polygon(self.screen, theme.saw_teeth, [base2, tip, base1])
            pg.draw.circle(self.screen, theme.saw_body, (cx, cy), int(saw.radius))
            pg.draw.circle(self.screen, theme.solid_outline, (cx, cy), int(saw.radius), 2)
            pg.draw.circle(self.screen, (42, 42, 54), (cx, cy), 5)

        # Player character + particles
        self.character.draw(pg, self.screen, world, dt, wx, wy)
        for p in self.particles:
            alpha_scale = max(0.2, p.life / p.max_life)
            pg.draw.circle(self.screen, p.color, (int(p.x) + wx, int(p.y) + wy), max(1, int(p.size * alpha_scale)))

        # Debug vectors (only when F1 enabled)
        if self.debug_enabled and predicted_pos is not None:
            px, py = int(predicted_pos[0]) + wx, int(predicted_pos[1]) + wy
            pg.draw.circle(self.screen, (88, 235, 255), (px, py), 7, 2)
            pg.draw.line(
                self.screen,
                (88, 235, 255),
                (int(world.player.rect.center_x) + wx, int(world.player.rect.center_y) + wy),
                (px, py),
                1,
            )
        if self.debug_enabled:
            dbg = (
                f"DEBUG: pos=({world.player.rect.x:.0f},{world.player.rect.y:.0f}) "
                f"cam=({world.camera.x:.0f},{world.camera.y:.0f}) "
                f"vel=({world.player.vx:.0f},{world.player.vy:.0f}) ground={world.player.on_ground}"
            )
            self.screen.blit(self.font_sm.render(dbg, True, (124, 226, 246)), (18, 52))
            if rejected_reasons:
                rej = self.font_sm.render(f"Fairness: {rejected_reasons[0]}", True, (255, 178, 108))
                self.screen.blit(rej, (18, 70))

    def _draw_hud_bar(self, world: WorldState, theme: LevelTheme, level_num: int, total_levels: int) -> None:
        pg = self.pygame
        bar = pg.Surface((self.width - 24, 34), pg.SRCALPHA)
        pg.draw.rect(bar, (14, 16, 24, 205), bar.get_rect(), border_radius=8)
        pg.draw.rect(bar, (*theme.hud_accent, 140), bar.get_rect(), width=1, border_radius=8)
        self.screen.blit(bar, (12, 10))

        left_txt = f"Level {level_num}/{total_levels}: {world.level_name}   |   Deaths: {world.deaths}   |   Time: {world.elapsed_time:.1f}s"
        self.screen.blit(self.font.render(left_txt, True, (234, 238, 246)), (24, 19))

        right_txt = "[Esc] Pause  [R] Retry  [F1] Debug"
        right_surf = self.font_sm.render(right_txt, True, (176, 186, 206))
        self.screen.blit(right_surf, (self.width - right_surf.get_width() - 24, 20))

        if world.last_taunt and not world.player.alive:
            taunt_surf = self.title_font.render(world.last_taunt, True, theme.hud_accent)
            card_w = taunt_surf.get_width() + 36
            card_h = 42
            card_x = self.width // 2 - card_w // 2
            card_y = 58
            card = pg.Surface((card_w, card_h), pg.SRCALPHA)
            pg.draw.rect(card, (16, 14, 22, 215), card.get_rect(), border_radius=10)
            pg.draw.rect(card, (*theme.hud_accent, 180), card.get_rect(), width=2, border_radius=10)
            self.screen.blit(card, (card_x, card_y))
            self.screen.blit(taunt_surf, (card_x + 18, card_y + 9))

    def _draw_center_modal(self, title: str, lines: list[str], accent: tuple[int, int, int]) -> None:
        pg = self.pygame
        dim = pg.Surface((self.width, self.height), pg.SRCALPHA)
        dim.fill((8, 10, 16, 165))
        self.screen.blit(dim, (0, 0))

        box_w, box_h = 560, 140 + len(lines) * 32
        bx = self.width // 2 - box_w // 2
        by = self.height // 2 - box_h // 2
        pg.draw.rect(self.screen, (24, 26, 38), (bx, by, box_w, box_h), border_radius=14)
        pg.draw.rect(self.screen, accent, (bx, by, box_w, box_h), width=2, border_radius=14)

        t_surf = self.title_font.render(title, True, accent)
        self.screen.blit(t_surf, (self.width // 2 - t_surf.get_width() // 2, by + 26))

        for i, line in enumerate(lines):
            l_surf = self.font.render(line, True, (226, 232, 242))
            self.screen.blit(l_surf, (self.width // 2 - l_surf.get_width() // 2, by + 76 + i * 32))

    def _draw_title_screen(self, theme: LevelTheme, total_levels: int) -> None:
        pg = self.pygame
        dim = pg.Surface((self.width, self.height), pg.SRCALPHA)
        dim.fill((12, 13, 22, 180))
        self.screen.blit(dim, (0, 0))

        title = self.hero_font.render("TRUST ISSUES", True, theme.hud_accent)
        sub = self.title_font.render("An AI-Driven 2D Ragebait Platformer", True, (226, 232, 246))
        self.screen.blit(title, (self.width // 2 - title.get_width() // 2, 135))
        self.screen.blit(sub, (self.width // 2 - sub.get_width() // 2, 198))

        card = pg.Rect(self.width // 2 - 250, 260, 500, 178)
        pg.draw.rect(self.screen, (24, 26, 38), card, border_radius=14)
        pg.draw.rect(self.screen, theme.hud_accent, card, width=2, border_radius=14)

        opts = [
            ("[Enter / Space]  Start Campaign", theme.checkpoint_lit),
            (f"[L]              Select Level (1 - {total_levels})", (224, 230, 244)),
            ("[A/D or Arrows]  Move   |   [Space/W/Up]  Jump", (176, 186, 206)),
            ("[Q]              Quit", (176, 186, 206)),
        ]
        for idx, (text, color) in enumerate(opts):
            surf = self.font.render(text, True, color)
            self.screen.blit(surf, (card.x + 36, card.y + 28 + idx * 34))

    def _draw_level_select(
        self,
        flow: GameFlowController,
        level_cards: list[LevelCardMeta],
    ) -> None:
        pg = self.pygame
        dim = pg.Surface((self.width, self.height), pg.SRCALPHA)
        dim.fill((12, 14, 22, 195))
        self.screen.blit(dim, (0, 0))

        header = self.title_font.render("SELECT LEVEL", True, (242, 208, 112))
        self.screen.blit(header, (self.width // 2 - header.get_width() // 2, 48))

        cols = min(3, max(1, len(level_cards)))
        card_w, card_h = 310, 146
        gap_x, gap_y = 24, 22
        total_w = cols * card_w + (cols - 1) * gap_x
        start_x = self.width // 2 - total_w // 2
        start_y = 110

        for idx, meta in enumerate(level_cards):
            row = idx // cols
            col = idx % cols
            cx = start_x + col * (card_w + gap_x)
            cy = start_y + row * (card_h + gap_y)
            card_rect = pg.Rect(cx, cy, card_w, card_h)
            card_theme = get_theme(meta.theme)
            selected = idx == flow.selected_index
            st = flow.stats[idx] if idx < len(flow.stats) else None

            bg = (34, 38, 56) if selected else (24, 26, 38)
            border = card_theme.hud_accent if selected else (72, 78, 102)
            pg.draw.rect(self.screen, bg, card_rect, border_radius=12)
            pg.draw.rect(self.screen, border, card_rect, width=3 if selected else 1, border_radius=12)
            pg.draw.rect(self.screen, card_theme.hud_accent, (cx + 12, cy + 14, 8, 28), border_radius=3)

            title_surf = self.font.render(f"{idx + 1}. {meta.name}", True, (238, 242, 250))
            self.screen.blit(title_surf, (cx + 28, cy + 16))
            sub_txt = meta.subtitle if len(meta.subtitle) <= 36 else meta.subtitle[:33].rstrip() + "..."
            sub_surf = self.font_sm.render(sub_txt, True, (172, 182, 202))
            self.screen.blit(sub_surf, (cx + 28, cy + 44))
            theme_surf = self.font_sm.render(f"Theme: {card_theme.display_name}", True, card_theme.hud_accent)
            self.screen.blit(theme_surf, (cx + 28, cy + 76))

            if st and st.cleared and st.best_time is not None:
                stat_txt = f"CLEARED  Best: {st.best_time:.1f}s"
                stat_col = (106, 236, 158)
            else:
                stat_txt = "NOT CLEARED YET"
                stat_col = (146, 154, 174)
            self.screen.blit(self.font_sm.render(stat_txt, True, stat_col), (cx + 28, cy + 108))

        hint = self.font.render(
            "[Left/Right] Choose   [Enter / Space] Play   [Esc] Back",
            True,
            (206, 214, 232),
        )
        self.screen.blit(hint, (self.width // 2 - hint.get_width() // 2, self.height - 54))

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
        wx = ox - int(world.camera.x)
        wy = oy - int(world.camera.y)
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
                    f"Time: {flow.last_clear_time:.2f}s   |   Deaths: {flow.last_clear_deaths}",
                    "[Enter / Space] Next Level",
                    "[R] Replay Level   |   [L] Level Select",
                ],
                (106, 236, 158),
            )
        elif mode == ScreenMode.VICTORY:
            total_deaths = flow.total_deaths if flow is not None else world.deaths
            total_time = flow.total_time if flow is not None else world.elapsed_time
            self._draw_center_modal(
                "ALL LEVELS CLEARED",
                [
                    f"Total Time: {total_time:.2f}s   |   Total Deaths: {total_deaths}",
                    "[Enter / Space] Play Again from Level 01",
                    "[L] Level Select   |   [Esc] Title Screen",
                ],
                (112, 242, 164),
            )

        if not self.headless_surface:
            pg.display.flip()

    def close(self) -> None:
        self.pygame.quit()
