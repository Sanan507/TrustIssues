"""Dedicated procedural 2D character renderer with pose animation, scarf physics, and expressions."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ai2dgame.engine.models import FloorPhase, HazardPhase, PlayerState, WorldState


@dataclass(slots=True)
class Afterimage:
    """Fading airborne motion silhouette."""

    x: float
    y: float
    width: float
    height: float
    life: float
    max_life: float


@dataclass
class CharacterRenderer:
    """Renders an expressive hooded platformer character decoupled from engine state."""

    scarf_nodes: list[tuple[float, float]] = field(default_factory=list)
    afterimages: list[Afterimage] = field(default_factory=list)
    blink_timer: float = 2.4
    blink_duration: float = 0.0
    idle_time: float = 0.0
    afterimage_cooldown: float = 0.0

    def reset(self) -> None:
        """Clear transient scarf and afterimage state on respawn or level load."""
        self.scarf_nodes.clear()
        self.afterimages.clear()
        self.blink_timer = 2.4
        self.blink_duration = 0.0
        self.afterimage_cooldown = 0.0

    def _is_hazard_near(self, world: WorldState) -> bool:
        px = world.player.rect.center_x
        py = world.player.rect.center_y
        for spike in world.spikes:
            if (
                spike.phase == HazardPhase.WARNING
                and abs(px - spike.rect.center_x) < 130.0
                and abs(py - spike.rect.center_y) < 120.0
            ):
                return True
        for floor in world.floors:
            if (
                floor.phase == FloorPhase.WARNING
                and abs(px - floor.rect.center_x) < 120.0
                and abs(py - floor.rect.center_y) < 100.0
            ):
                return True
        for wall in world.walls:
            if (
                wall.phase == HazardPhase.WARNING
                and abs(px - wall.rect.center_x) < 130.0
                and abs(py - wall.rect.center_y) < 130.0
            ):
                return True
        return False

    def _update_visuals(self, world: WorldState, dt: float) -> None:
        player = world.player
        self.idle_time += dt

        # Periodic blink timer
        if self.blink_duration > 0.0:
            self.blink_duration = max(0.0, self.blink_duration - dt)
        else:
            self.blink_timer -= dt
            if self.blink_timer <= 0.0:
                self.blink_duration = 0.11
                self.blink_timer = 2.6 + (world.elapsed_time % 1.4)

        # Update afterimages when moving fast in the air
        alive_ghosts: list[Afterimage] = []
        for ghost in self.afterimages:
            ghost.life -= dt
            if ghost.life > 0.0:
                alive_ghosts.append(ghost)
        self.afterimages = alive_ghosts

        self.afterimage_cooldown = max(0.0, self.afterimage_cooldown - dt)
        speed_sq = player.vx * player.vx + player.vy * player.vy
        if player.alive and not player.on_ground and speed_sq > 130000.0 and self.afterimage_cooldown <= 0.0:
            self.afterimages.append(
                Afterimage(
                    x=player.rect.x,
                    y=player.rect.y,
                    width=player.rect.width,
                    height=player.rect.height,
                    life=0.14,
                    max_life=0.14,
                )
            )
            self.afterimage_cooldown = 0.035

        # Update 4-node trailing scarf physics
        anchor_x = player.rect.center_x - player.facing * 4.0
        anchor_y = player.rect.y + 13.0
        if not self.scarf_nodes:
            self.scarf_nodes = [(anchor_x - i * player.facing * 5.0, anchor_y) for i in range(4)]
        else:
            self.scarf_nodes[0] = (anchor_x, anchor_y)
            wind_x = -player.facing * 12.0 - player.vx * 0.025
            wind_y = math.sin(self.idle_time * 9.0) * 1.6 - player.vy * 0.012
            seg_len = 5.5
            for idx in range(1, len(self.scarf_nodes)):
                px_prev, py_prev = self.scarf_nodes[idx - 1]
                nx, ny = self.scarf_nodes[idx]
                nx += (px_prev + wind_x * 0.35 - nx) * min(1.0, 18.0 * dt)
                ny += (py_prev + 1.2 + wind_y * 0.35 - ny) * min(1.0, 18.0 * dt)
                dx = nx - px_prev
                dy = ny - py_prev
                dist = math.hypot(dx, dy)
                if dist > seg_len and dist > 1e-4:
                    nx = px_prev + (dx / dist) * seg_len
                    ny = py_prev + (dy / dist) * seg_len
                self.scarf_nodes[idx] = (nx, ny)

    def _draw_afterimages(self, pg, screen, wx: int, wy: int) -> None:
        for ghost in self.afterimages:
            ratio = max(0.0, ghost.life / ghost.max_life)
            surf = pg.Surface((int(ghost.width), int(ghost.height)), pg.SRCALPHA)
            alpha = int(75 * ratio)
            pg.draw.rect(surf, (132, 186, 255, alpha), (0, 0, int(ghost.width), int(ghost.height)), border_radius=6)
            screen.blit(surf, (int(ghost.x) + wx, int(ghost.y) + wy))

    def draw(self, pg, screen, world: WorldState, dt: float, wx: int, wy: int) -> None:
        """Update character animation state and draw the adventurer at world offset (wx, wy)."""
        self._update_visuals(world, dt)
        player: PlayerState = world.player
        if not player.alive:
            return

        self._draw_afterimages(pg, screen, wx, wy)

        r = player.rect
        running = player.on_ground and abs(player.vx) > 25.0
        airborne_up = not player.on_ground and player.vy < -40.0
        airborne_down = not player.on_ground and player.vy >= -40.0

        idle_bob = math.sin(self.idle_time * 4.5) * 1.1 if (player.on_ground and not running) else 0.0
        run_bob = abs(math.sin(player.run_cycle * 1.8)) * 2.2 if running else 0.0

        draw_w = max(14.0, r.width * player.squash_x)
        draw_h = max(18.0, r.height * player.squash_y)
        cx = r.center_x + wx
        bottom_y = r.bottom + wy - run_bob

        # Trailing crimson scarf behind character
        if len(self.scarf_nodes) >= 2:
            pts = [(int(sx) + wx, int(sy) + wy) for sx, sy in self.scarf_nodes]
            pg.draw.lines(screen, (142, 32, 48), False, pts, 6)
            pg.draw.lines(screen, (232, 68, 86), False, pts, 4)

        # Animated legs and boots
        leg_top_y = int(bottom_y - 9)
        boot_y_base = int(bottom_y - 2)
        if running:
            stride = math.sin(player.run_cycle * 1.8) * 5.5
            left_foot_x = int(cx - 4 + stride)
            right_foot_x = int(cx + 4 - stride)
            left_lift = int(max(0.0, -math.cos(player.run_cycle * 1.8)) * 4.0)
            right_lift = int(max(0.0, math.cos(player.run_cycle * 1.8)) * 4.0)
        elif airborne_up:
            left_foot_x = int(cx - 5)
            right_foot_x = int(cx + 5)
            left_lift = 4
            right_lift = 2
        elif airborne_down:
            left_foot_x = int(cx - 6)
            right_foot_x = int(cx + 6)
            left_lift = 1
            right_lift = 1
        else:
            left_foot_x = int(cx - 4)
            right_foot_x = int(cx + 4)
            left_lift = 0
            right_lift = 0

        for foot_x, lift in ((left_foot_x, left_lift), (right_foot_x, right_lift)):
            foot_y = boot_y_base - lift
            pg.draw.line(screen, (36, 40, 56), (int(cx), leg_top_y), (foot_x, foot_y), 4)
            pg.draw.rect(screen, (218, 128, 72), (foot_x - 3, foot_y - 2, 7, 4), border_radius=2)

        # Cloak / tunic torso
        torso_w = int(draw_w * 0.78)
        torso_h = int(draw_h * 0.44)
        torso_x = int(cx - torso_w * 0.5)
        torso_y = int(bottom_y - 8 - torso_h + idle_bob)
        torso_rect = pg.Rect(torso_x, torso_y, torso_w, torso_h)
        pg.draw.rect(screen, (52, 68, 108), torso_rect, border_radius=4)
        pg.draw.rect(screen, (26, 30, 46), torso_rect, width=2, border_radius=4)
        # Tunic belt accent
        pg.draw.rect(screen, (230, 174, 86), (torso_x + 2, torso_y + torso_h - 5, torso_w - 4, 2))

        # Swinging front arm
        arm_anchor = (int(cx + player.facing * 2), torso_y + 4)
        if running:
            arm_dx = int(-math.sin(player.run_cycle * 1.8) * 6.0)
            arm_dy = 7
        elif not player.on_ground:
            arm_dx = int(-player.facing * 5)
            arm_dy = -3 if airborne_up else 4
        else:
            arm_dx = int(player.facing * 4)
            arm_dy = 7
        pg.draw.line(screen, (240, 232, 224), arm_anchor, (arm_anchor[0] + arm_dx, arm_anchor[1] + arm_dy), 3)

        # Hooded head
        head_w = int(draw_w * 0.88)
        head_h = int(draw_h * 0.48)
        head_x = int(cx - head_w * 0.5)
        head_y = int(torso_y - head_h + 3)
        head_rect = pg.Rect(head_x, head_y, head_w, head_h)
        pg.draw.rect(screen, (238, 242, 250), head_rect, border_radius=6)
        pg.draw.rect(screen, (28, 34, 52), head_rect, width=2, border_radius=6)

        # Scarf collar around neck
        pg.draw.rect(screen, (226, 62, 82), (head_x + 1, torso_y - 1, head_w - 2, 4), border_radius=2)

        # Dark face visor recessed on facing side
        visor_w = max(10, int(head_w * 0.64))
        visor_h = max(7, int(head_h * 0.48))
        visor_x = int(cx + player.facing * 2.5 - visor_w * 0.5)
        visor_y = head_y + int(head_h * 0.30)
        visor_rect = pg.Rect(visor_x, visor_y, visor_w, visor_h)
        pg.draw.rect(screen, (26, 30, 44), visor_rect, border_radius=3)

        # Expressive eyes (blink or wide-eyed when falling fast / near active warning)
        alarmed = player.vy > 480.0 or self._is_hazard_near(world)
        blinking = self.blink_duration > 0.0 and not alarmed
        eye_y = visor_y + visor_h // 2
        eye_l_x = visor_x + int(visor_w * 0.32) + player.facing
        eye_r_x = visor_x + int(visor_w * 0.72) + player.facing
        eye_color = (255, 224, 130) if alarmed else (142, 232, 255)

        if blinking:
            pg.draw.line(screen, eye_color, (eye_l_x - 2, eye_y), (eye_l_x + 2, eye_y), 2)
            pg.draw.line(screen, eye_color, (eye_r_x - 2, eye_y), (eye_r_x + 2, eye_y), 2)
        else:
            radius = 3 if alarmed else 2
            pg.draw.circle(screen, eye_color, (eye_l_x, eye_y), radius)
            pg.draw.circle(screen, eye_color, (eye_r_x, eye_y), radius)
