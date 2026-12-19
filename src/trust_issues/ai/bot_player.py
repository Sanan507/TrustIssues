"""Autonomous Bot Player navigating verified paths and dodging live traps."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from ..config import COLS, ROWS, TILE_SIZE
from ..math_utils import Vec2, clampi

if TYPE_CHECKING:
    from ..entities.player import PlayerExplorer
    from ..entities.traps import TrapFloor, TrapSpike, TrapWall


class BotPlayer:
    """Autonomous test runner for Trust-Issues stages."""

    def __init__(self) -> None:
        self.waypoints: list[Vec2] = []
        self.current_wp_idx: int = 0
        self.status_text: str = "Idle"

        self._stuck_timer: float = 0.0
        self._last_pos: Vec2 = Vec2(0.0, 0.0)
        self._jump_hold_timer: float = 0.0
        self._jump_cooldown: float = 0.0
        self._dash_cooldown: float = 0.0
        self._was_holding_jump: bool = False

    def set_path(self, path_pts: list[Vec2]) -> None:
        self.waypoints = list(path_pts)
        self.current_wp_idx = 1 if len(self.waypoints) > 1 else 0
        self._stuck_timer = 0.0

    def reset(self) -> None:
        self.current_wp_idx = 1 if len(self.waypoints) > 1 else 0
        self._stuck_timer = 0.0
        self._jump_hold_timer = 0.0
        self._jump_cooldown = 0.0
        self._dash_cooldown = 0.0
        self._was_holding_jump = False
        self.status_text = "Pathing"

    def compute_controls(
        self,
        player: PlayerExplorer | None,
        delta: float,
        solid_cells: set[tuple[int, int]],
        spikes: list[TrapSpike],
        floors: list[TrapFloor],
        walls: list[TrapWall],
        goal_positions: list[Vec2],
    ) -> dict[str, Any]:
        if player is None or player.is_dead or player.is_locked:
            return {"move": 0.0, "jump_pressed": False, "jump_released": False, "dash_pressed": False}

        self._jump_cooldown = max(0.0, self._jump_cooldown - delta)
        self._dash_cooldown = max(0.0, self._dash_cooldown - delta)

        p_pos = player.position
        body_cy = p_pos.y - 23.0
        g_dir = player.gravity_dir
        on_floor = player.on_floor

        target = Vec2(1140.0, 600.0)
        if goal_positions:
            target = goal_positions[0]
            if g_dir < 0 and len(goal_positions) > 1:
                target = goal_positions[1]

        if self.waypoints:
            while self.current_wp_idx < len(self.waypoints) - 1:
                wp = self.waypoints[self.current_wp_idx]
                next_wp = self.waypoints[self.current_wp_idx + 1]
                close = p_pos.distance_to(wp) < 48.0
                seg_dx = next_wp.x - wp.x
                passed_x = (
                    abs(seg_dx) > 18.0
                    and (p_pos.x - wp.x) * seg_dx > 0.0
                    and abs((p_pos.y - wp.y) * float(g_dir)) < 56.0
                )
                if close or passed_x:
                    self.current_wp_idx += 1
                else:
                    break
            target = self.waypoints[clampi(self.current_wp_idx, 0, len(self.waypoints) - 1)]

        dx = target.x - p_pos.x
        dy = (target.y - p_pos.y) * float(g_dir)
        move_dir = 1.0 if dx >= -8.0 else -1.0
        if abs(dx) < 10.0:
            move_dir = 0.0

        want_jump = False
        want_dash = False
        jump_hold = 0.24
        self.status_text = "Advancing"

        # 1. Jump if target waypoint is higher relative to gravity (stairs / ledges)
        if on_floor and dy < -26.0 and self._jump_cooldown <= 0.0:
            want_jump = True
            jump_hold = 0.28 if dy < -65.0 else 0.20
            self.status_text = "Climbing"

        # 2. Lookahead for pits / telegraphing or open TrapFloors ahead
        if on_floor and abs(move_dir) > 0.1:
            look_x = p_pos.x + move_dir * 34.0
            c_ahead = clampi(int(math.floor(look_x / TILE_SIZE)), 0, COLS - 1)
            r_below = clampi(
                int(math.floor((p_pos.y + (4.0 if g_dir > 0 else -50.0)) / TILE_SIZE)),
                0,
                ROWS - 1,
            )
            has_floor_ahead = (c_ahead, r_below) in solid_cells
            trap_floor_open = False
            for fl in floors:
                if fl.visible and fl.state != "SOLID":
                    half_w = float(getattr(fl, "width_tiles", 2)) * 20.0 + 18.0
                    if abs(look_x - fl.position.x) < half_w and abs(body_cy - fl.position.y) < 75.0:
                        has_floor_ahead = False
                        trap_floor_open = True
                        break
            descending_near = dy > 70.0 and abs(dx) < 180.0 and not trap_floor_open
            if not has_floor_ahead and not descending_near and self._jump_cooldown <= 0.0:
                want_jump = True
                jump_hold = 0.26
                self.status_text = "Clearing Pit"

        # 3. Lookahead for wall ahead (probe body interior, never floor/ceiling row)
        if on_floor and abs(move_dir) > 0.1:
            wall_c = clampi(int(math.floor((p_pos.x + move_dir * 26.0) / TILE_SIZE)), 0, COLS - 1)
            wall_r_low = clampi(int(math.floor((p_pos.y - 14.0) / TILE_SIZE)), 0, ROWS - 1)
            wall_r_high = clampi(int(math.floor((p_pos.y - 34.0) / TILE_SIZE)), 0, ROWS - 1)
            if (
                (wall_c, wall_r_low) in solid_cells or (wall_c, wall_r_high) in solid_cells
            ) and self._jump_cooldown <= 0.0:
                want_jump = True
                jump_hold = 0.26
                self.status_text = "Vaulting Wall"
            for wl in walls:
                if not wl.visible:
                    continue
                wdx = (wl.position.x - p_pos.x) * move_dir
                half_h = float(getattr(wl, "height_tiles", 2)) * 20.0 + 24.0
                if 0.0 <= wdx < 68.0 and abs(wl.position.y - body_cy) < half_h:
                    if self._jump_cooldown <= 0.0:
                        want_jump = True
                        jump_hold = 0.26
                        self.status_text = "Vaulting TrapWall"
                    break

        # 4. Reactive dodge for telegraphing/extended spikes
        if abs(move_dir) > 0.1:
            for sp in spikes:
                if not sp.visible or sp.state == "RETRACTED":
                    continue
                sdx = (sp.position.x - p_pos.x) * move_dir
                sdy = abs(sp.position.y - body_cy)
                if -10.0 < sdx < 95.0 and sdy < 58.0:
                    if on_floor and self._jump_cooldown <= 0.0:
                        want_jump = True
                        jump_hold = 0.24
                        self.status_text = "Dodging Spike"
                    elif not on_floor and 5.0 < sdx < 75.0 and self._dash_cooldown <= 0.0:
                        want_dash = True
                        self.status_text = "Dash-Clear Spike"
                    break

        # 5. Mid-air dash across wide gaps
        if (
            not on_floor
            and abs(move_dir) > 0.1
            and abs(dx) > 105.0
            and self._dash_cooldown <= 0.0
            and abs(player.velocity.y) < 170.0
        ):
            want_dash = True
            self.status_text = "Air Dash"

        # 6. Anti-stuck recovery
        if p_pos.distance_to(self._last_pos) < 18.0 * delta:
            self._stuck_timer += delta
            if self._stuck_timer > 0.45:
                if self._jump_cooldown <= 0.0:
                    want_jump = True
                elif self._dash_cooldown <= 0.0:
                    want_dash = True
                if self._stuck_timer > 0.95 and self.current_wp_idx < len(self.waypoints) - 1:
                    self.current_wp_idx += 1
                    self._stuck_timer = 0.0
                self.status_text = "Recovering"
        else:
            self._stuck_timer = max(0.0, self._stuck_timer - delta * 2.0)
        self._last_pos = p_pos

        jump_pressed = False
        jump_released = False
        if want_jump:
            jump_pressed = True
            self._jump_hold_timer = jump_hold
            self._jump_cooldown = 0.26
            self._was_holding_jump = True
        elif self._jump_hold_timer > 0.0:
            self._jump_hold_timer -= delta
            if self._jump_hold_timer <= 0.0 and self._was_holding_jump:
                jump_released = True
                self._was_holding_jump = False

        dash_pressed = False
        if want_dash:
            dash_pressed = True
            self._dash_cooldown = 0.85

        return {
            "move": move_dir,
            "jump_pressed": jump_pressed,
            "jump_released": jump_released,
            "dash_pressed": dash_pressed,
        }
