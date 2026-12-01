"""Pixel-art character renderer operating on the 2x virtual surface (540x300)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ai2dgame.engine.models import FloorPhase, HazardPhase, PlayerState, WorldState
from ai2dgame.ui.pixel_art import PIXEL_SCALE


@dataclass(slots=True)
class Afterimage:
    """Fading airborne pixel silhouette."""

    x: float
    y: float
    width: float
    height: float
    life: float
    max_life: float


@dataclass
class CharacterRenderer:
    """Draws an animated pixel-art adventurer with scarf physics and hazard reactions."""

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

        if self.blink_duration > 0.0:
            self.blink_duration = max(0.0, self.blink_duration - dt)
        else:
            self.blink_timer -= dt
            if self.blink_timer <= 0.0:
                self.blink_duration = 0.11
                self.blink_timer = 2.5 + (world.elapsed_time % 1.4)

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

        anchor_x = player.rect.center_x - player.facing * 4.0
        anchor_y = player.rect.y + 13.0
        if not self.scarf_nodes:
            self.scarf_nodes = [(anchor_x - i * player.facing * 6.0, anchor_y) for i in range(4)]
        else:
            self.scarf_nodes[0] = (anchor_x, anchor_y)
            wind_x = -player.facing * 14.0 - player.vx * 0.03
            wind_y = math.sin(self.idle_time * 10.0) * 1.8 - player.vy * 0.012
            seg_len = 6.0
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

    def _draw_afterimages(self, pg, surface, wx: int, wy: int) -> None:
        for ghost in self.afterimages:
            ratio = max(0.0, ghost.life / ghost.max_life)
            gw = max(4, int(ghost.width // PIXEL_SCALE))
            gh = max(6, int(ghost.height // PIXEL_SCALE))
            gx = int(ghost.x // PIXEL_SCALE) + wx
            gy = int(ghost.y // PIXEL_SCALE) + wy
            surf = pg.Surface((gw, gh), pg.SRCALPHA)
            pg.draw.rect(surf, (124, 188, 255, int(85 * ratio)), (1, 1, gw - 2, gh - 2))
            surface.blit(surf, (gx, gy))

    def draw(self, pg, surface, world: WorldState, dt: float, wx: int, wy: int) -> None:
        """Draw pixel-art player onto the virtual surface at virtual world offset (wx, wy)."""
        self._update_visuals(world, dt)
        player: PlayerState = world.player
        if not player.alive:
            return

        self._draw_afterimages(pg, surface, wx, wy)

        r = player.rect
        running = player.on_ground and abs(player.vx) > 25.0
        airborne_up = not player.on_ground and player.vy < -40.0
        airborne_down = not player.on_ground and player.vy >= -40.0

        idle_bob = 1 if (player.on_ground and not running and math.sin(self.idle_time * 4.2) > 0.35) else 0
        run_bob = 1 if (running and abs(math.sin(player.run_cycle * 1.8)) > 0.65) else 0

        # Convert world size to virtual pixel units
        vw = max(8, int(round((r.width * player.squash_x) / PIXEL_SCALE)))
        vh = max(10, int(round((r.height * player.squash_y) / PIXEL_SCALE)))
        cx = int(round(r.center_x / PIXEL_SCALE)) + wx
        bottom_y = int(round(r.bottom / PIXEL_SCALE)) + wy - run_bob

        # Trailing pixel scarf (drawn behind body)
        for idx in range(len(self.scarf_nodes) - 1, 0, -1):
            sx = int(round(self.scarf_nodes[idx][0] / PIXEL_SCALE)) + wx
            sy = int(round(self.scarf_nodes[idx][1] / PIXEL_SCALE)) + wy
            pg.draw.rect(surface, (142, 32, 48), (sx - 1, sy, 3, 3))
            pg.draw.rect(surface, (234, 68, 86), (sx - 1, sy, 2, 2))

        # Pixel legs & leather boots
        if running:
            stride = int(round(math.sin(player.run_cycle * 1.8) * 3.0))
            l_fx = cx - 2 + stride
            r_fx = cx + 1 - stride
            l_lift = 2 if math.cos(player.run_cycle * 1.8) < -0.2 else 0
            r_lift = 2 if math.cos(player.run_cycle * 1.8) > 0.2 else 0
        elif airborne_up:
            l_fx, r_fx = cx - 3, cx + 2
            l_lift, r_lift = 2, 1
        elif airborne_down:
            l_fx, r_fx = cx - 4, cx + 3
            l_lift, r_lift = 1, 1
        else:
            l_fx, r_fx = cx - 3, cx + 1
            l_lift, r_lift = 0, 0

        for fx, lift in ((l_fx, l_lift), (r_fx, r_lift)):
            fy = bottom_y - lift
            pg.draw.rect(surface, (34, 38, 54), (fx, fy - 4, 2, 3))
            pg.draw.rect(surface, (216, 124, 68), (fx, fy - 2, 3, 2))

        # Pixel tunic torso
        torso_w = max(8, int(vw * 0.78))
        torso_h = max(6, int(vh * 0.42))
        torso_x = cx - torso_w // 2
        torso_y = bottom_y - 4 - torso_h + idle_bob
        pg.draw.rect(surface, (24, 28, 44), (torso_x - 1, torso_y - 1, torso_w + 2, torso_h + 2))
        pg.draw.rect(surface, (56, 74, 118), (torso_x, torso_y, torso_w, torso_h))
        # Tunic highlight & gold belt
        pg.draw.rect(surface, (82, 106, 156), (torso_x, torso_y, torso_w, 2))
        pg.draw.rect(surface, (232, 178, 84), (torso_x, torso_y + torso_h - 2, torso_w, 1))

        # Front pixel arm
        if running:
            arm_dx = int(round(-math.sin(player.run_cycle * 1.8) * 3.0))
            arm_y = torso_y + 2
        elif not player.on_ground:
            arm_dx = -player.facing * 3
            arm_y = torso_y - (2 if airborne_up else 1)
        else:
            arm_dx = player.facing * 2
            arm_y = torso_y + 2
        arm_x = cx + arm_dx - 1
        pg.draw.rect(surface, (26, 30, 46), (arm_x - 1, arm_y - 1, 4, 4))
        pg.draw.rect(surface, (238, 224, 210), (arm_x, arm_y, 2, 2))

        # Hooded head
        head_w = max(9, int(vw * 0.90))
        head_h = max(7, int(vh * 0.48))
        head_x = cx - head_w // 2
        head_y = torso_y - head_h + 1
        pg.draw.rect(surface, (24, 28, 44), (head_x - 1, head_y - 1, head_w + 2, head_h + 2))
        pg.draw.rect(surface, (236, 240, 248), (head_x, head_y, head_w, head_h))
        pg.draw.rect(surface, (255, 255, 255), (head_x + 1, head_y, head_w - 2, 1))

        # Scarf collar
        pg.draw.rect(surface, (226, 62, 82), (head_x, torso_y - 1, head_w, 2))

        # Dark pixel visor
        visor_w = max(6, head_w - 3)
        visor_h = max(4, head_h // 2)
        visor_x = head_x + (2 if player.facing > 0 else 1)
        visor_y = head_y + 2
        pg.draw.rect(surface, (22, 26, 40), (visor_x, visor_y, visor_w, visor_h))

        # Pixel eyes (blinking or wide-eyed alarmed)
        alarmed = player.vy > 480.0 or self._is_hazard_near(world)
        blinking = self.blink_duration > 0.0 and not alarmed
        eye_y = visor_y + 1
        eye_lx = visor_x + 1 + (1 if player.facing > 0 else 0)
        eye_rx = visor_x + visor_w - 3 + (0 if player.facing > 0 else -1)
        eye_col = (255, 224, 120) if alarmed else (136, 232, 255)

        if blinking:
            pg.draw.rect(surface, eye_col, (eye_lx, eye_y + 1, 2, 1))
            pg.draw.rect(surface, eye_col, (eye_rx, eye_y + 1, 2, 1))
        elif alarmed:
            pg.draw.rect(surface, eye_col, (eye_lx, eye_y, 2, 2))
            pg.draw.rect(surface, eye_col, (eye_rx, eye_y, 2, 2))
            # Tiny pixel "!" warning pop above hood
            pg.draw.rect(surface, (255, 212, 82), (cx - 1, head_y - 7, 2, 3))
            pg.draw.rect(surface, (255, 212, 82), (cx - 1, head_y - 3, 2, 1))
        else:
            pg.draw.rect(surface, eye_col, (eye_lx, eye_y, 1, 2))
            pg.draw.rect(surface, eye_col, (eye_rx, eye_y, 1, 2))
