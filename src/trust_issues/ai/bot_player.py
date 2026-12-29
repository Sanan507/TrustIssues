"""Autonomous Bot Player navigating verified paths and dodging live traps."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Sequence

from ..config import COLS, ROWS, TILE_SIZE
from ..math_utils import RectF, Vec2, clampi
from .motion_planner import MotionPlanner, Switchback

if TYPE_CHECKING:
    from ..entities.player import PlayerExplorer
    from ..entities.traps import TrapFloor, TrapSpike, TrapWall


class BotPlayer:
    """Autonomous test runner for Trust-Issues stages."""

    def __init__(self) -> None:
        self.gaps = ()
        self._checked_climb = False
        self.planner = MotionPlanner()
        self._region_anchor = Vec2()
        self._region_time = 0.0
        self.waypoints: list[Vec2] = []
        self.current_wp_idx: int = 0
        self.status_text: str = "Idle"
        self.needs_repath: bool = False

        self._stuck_timer: float = 0.0
        self._last_pos: Vec2 = Vec2(0.0, 0.0)
        self._progress_anchor: Vec2 = Vec2(0.0, 0.0)
        self._progress_timer: float = 0.0
        self._progress_wp_idx: int = -1
        self._unstick_dir: float = 0.0
        self._unstick_timer: float = 0.0
        self._overhang_escape_dir: float = 0.0
        self._overhang_timer: float = 0.0
        self._last_gravity_dir: int = 1
        self._jump_hold_timer: float = 0.0
        self._jump_cooldown: float = 0.0
        self._dash_cooldown: float = 0.0
        self._was_holding_jump: bool = False

    def set_path(self, path_pts: list[Vec2], current_pos: Vec2 | None = None) -> None:
        self.waypoints = list(path_pts)
        self.needs_repath = False
        self._stuck_timer = 0.0
        self._progress_timer = 0.0
        self._progress_wp_idx = -1
        if not self.waypoints:
            self.current_wp_idx = 0
            return
        if current_pos is not None and len(self.waypoints) > 1:
            body_pos = Vec2(current_pos.x, current_pos.y - 23.0)
            nearest_idx = min(
                range(len(self.waypoints)),
                key=lambda i: self.waypoints[i].distance_to(body_pos),
            )
            self.current_wp_idx = min(nearest_idx + 1, len(self.waypoints) - 1)
            self._progress_anchor = body_pos
        else:
            self.current_wp_idx = 1 if len(self.waypoints) > 1 else 0
            self._progress_anchor = Vec2(0.0, 0.0)

    def reset(self) -> None:
        self.planner.steps.clear()
        self.planner.climb = None
        self._checked_climb = False
        self.current_wp_idx = 1 if len(self.waypoints) > 1 else 0
        self.needs_repath = False
        self._stuck_timer = 0.0
        self._progress_anchor = Vec2(0.0, 0.0)
        self._progress_timer = 0.0
        self._progress_wp_idx = -1
        self._unstick_dir = 0.0
        self._unstick_timer = 0.0
        self._overhang_escape_dir = 0.0
        self._overhang_timer = 0.0
        self._last_gravity_dir = 1
        self._jump_hold_timer = 0.0
        self._jump_cooldown = 0.0
        self._dash_cooldown = 0.0
        self._was_holding_jump = False
        self.status_text = "Pathing"

    @staticmethod
    def _is_dynamic_surface_under(
        look_x: float,
        foot_y: float,
        g_dir: int,
        platforms: Sequence[Any],
        stairs: Sequence[Any],
    ) -> bool:
        for pl in platforms:
            if not getattr(pl, "visible", False):
                continue
            r = pl.get_current_rect()
            if r.left - 8.0 <= look_x <= r.right + 8.0:
                surf_y = r.top if g_dir > 0 else r.bottom
                if abs(foot_y - surf_y) < 18.0:
                    return True
        for st in stairs:
            if not getattr(st, "visible", False):
                continue
            for sr in st.get_current_step_rects():
                if sr.left - 8.0 <= look_x <= sr.right + 8.0:
                    surf_y = sr.top if g_dir > 0 else sr.bottom
                    if abs(foot_y - surf_y) < 18.0:
                        return True
        return False

    @staticmethod
    def _find_overhang_escape_dir(
        p_pos: Vec2,
        target: Vec2,
        next_target: Vec2 | None,
        g_dir: int,
        solid_cells: set[tuple[int, int]],
    ) -> float:
        """Return horizontal escape direction if solid overhead blocks jumping to target."""
        c_now = clampi(int(math.floor(p_pos.x / TILE_SIZE)), 0, COLS - 1)
        head_y = p_pos.y - 52.0 if g_dir > 0 else p_pos.y + 8.0
        head_r = clampi(int(math.floor(head_y / TILE_SIZE)), 0, ROWS - 1)
        target_r = clampi(int(math.floor(target.y / TILE_SIZE)), 0, ROWS - 1)
        step_r = -1 if g_dir > 0 else 1

        def _shaft_blocked(col: int) -> bool:
            r = head_r
            for _ in range(10):
                if (col, r) in solid_cells:
                    return True
                if r == target_r or (g_dir > 0 and r < target_r) or (g_dir < 0 and r > target_r):
                    break
                r += step_r
                if r < 0 or r >= ROWS:
                    break
            return False

        # Check current column and immediate horizontal offset toward target
        if not _shaft_blocked(c_now):
            return 0.0

        bias_x = (next_target.x if next_target is not None else target.x) - p_pos.x
        best_dir = 0.0
        best_score = 1e9
        for side in (-1, 1):
            for dist in range(1, 8):
                cc = c_now + side * dist
                if cc <= 0 or cc >= COLS - 1:
                    break
                # Stop scanning through a solid wall at body height
                r_low = clampi(int(math.floor((p_pos.y - 14.0) / TILE_SIZE)), 0, ROWS - 1)
                r_high = clampi(int(math.floor((p_pos.y - 34.0) / TILE_SIZE)), 0, ROWS - 1)
                if (cc, r_low) in solid_cells or (cc, r_high) in solid_cells:
                    break
                if not _shaft_blocked(cc):
                    score = float(dist)
                    if bias_x * float(side) > 10.0:
                        score -= 0.45
                    if score < best_score:
                        best_score = score
                        best_dir = float(side)
                    break
        return best_dir

    def _pick_open_dir(
        self,
        p_pos: Vec2,
        solid_cells: set[tuple[int, int]],
        preferred: float,
    ) -> float:
        c_now = clampi(int(math.floor(p_pos.x / TILE_SIZE)), 0, COLS - 1)
        r_low = clampi(int(math.floor((p_pos.y - 14.0) / TILE_SIZE)), 0, ROWS - 1)
        r_high = clampi(int(math.floor((p_pos.y - 34.0) / TILE_SIZE)), 0, ROWS - 1)

        def _clearance(side: int) -> int:
            for d in range(1, 6):
                cc = c_now + side * d
                if cc <= 0 or cc >= COLS - 1:
                    return d - 1
                if (cc, r_low) in solid_cells or (cc, r_high) in solid_cells:
                    return d - 1
            return 5

        left_c = _clearance(-1)
        right_c = _clearance(1)
        if preferred < 0.0 and left_c >= 1 and right_c <= left_c:
            return -1.0
        if preferred > 0.0 and right_c >= 1 and left_c <= right_c:
            return 1.0
        return -1.0 if left_c > right_c else 1.0

    def compute_controls(
        self,
        player: PlayerExplorer | None,
        delta: float,
        solid_cells: set[tuple[int, int]],
        spikes: list[TrapSpike],
        floors: list[TrapFloor],
        walls: list[TrapWall],
        goal_positions: list[Vec2],
        platforms: Sequence[Any] = (),
        stairs: Sequence[Any] = (),
        solids: list[tuple[RectF, Any]] | None = None,
        portal: RectF | None = None,
    ) -> dict[str, Any]:
        if player is None or player.is_dead or player.is_locked:
            return {"move": 0.0, "jump_pressed": False, "jump_released": False, "dash_pressed": False}

        self._jump_cooldown = max(0.0, self._jump_cooldown - delta)
        self._dash_cooldown = max(0.0, self._dash_cooldown - delta)
        self._overhang_timer = max(0.0, self._overhang_timer - delta)
        self._unstick_timer = max(0.0, self._unstick_timer - delta)

        p_pos = player.position
        body_cy = p_pos.y - 23.0
        body_pos = Vec2(p_pos.x, body_cy)
        g_dir = player.gravity_dir
        on_floor = player.on_floor

        if g_dir != self._last_gravity_dir:
            self._last_gravity_dir = g_dir
            self.needs_repath = True
            self._overhang_timer = 0.0
            self._unstick_timer = 0.0

        if solids is not None and portal is not None:
            # A valid short plan can loop between two ledges on a switchback.
            # Track progress across plans, including frames that return early below.
            if self._region_time == 0 or body_pos.distance_to(self._region_anchor) > 155:
                self._region_anchor = body_pos
                self._region_time = 0.0
            self._region_time += delta
            if self._region_time >= 2.0 and on_floor:
                self.needs_repath = True
                self.planner.steps.clear()
                self._region_time = 0.0
            if not self._checked_climb:
                self._checked_climb = True
                if getattr(player.game_state, "current_level", 0) in (4, 6):
                    self.planner.climb = Switchback.from_solids(solids, player.spawn_position, portal)
            if self.planner.climb:
                # Do not count retractable floors as secure landings.
                gaps = tuple((fl.position.x, fl.position.y) for fl in floors if fl.visible)
                if gaps != self.gaps:
                    self.planner.steps.clear()
                    self.gaps = gaps
                solids = [(r, o) for r, o in solids if type(o).__name__ != "TrapFloor"]
            step = self.planner.next_step(
                player, delta, solids, [sp.hurt_rect for sp in spikes if sp.visible], portal, self.waypoints
            )
            if step is not None:
                if step.dash or player._dash_timer > 0:
                    self.status_text = "Planned Dash"
                elif step.jump or not on_floor:
                    self.status_text = "Aiming for Landing"
                else:
                    self.status_text = "Following Plan"
                return {
                    "move": step.move,
                    "jump_pressed": step.jump,
                    "jump_released": step.release,
                    "dash_pressed": step.dash,
                }

        # Fall back to reactive steering if no better landing was found within budget.

        live_goal = Vec2(1140.0, 578.0)
        if goal_positions:
            live_goal = goal_positions[0]
            if g_dir < 0 and len(goal_positions) > 1:
                live_goal = goal_positions[1]
            # Normalize goal center height relative to gravity
            live_goal = Vec2(live_goal.x, live_goal.y + (-22.0 if g_dir > 0 else 22.0))

        target = live_goal
        next_target: Vec2 | None = None
        if self.waypoints:
            while self.current_wp_idx < len(self.waypoints) - 1:
                wp = self.waypoints[self.current_wp_idx]
                next_wp = self.waypoints[self.current_wp_idx + 1]
                close = body_pos.distance_to(wp) < 46.0
                seg_dx = next_wp.x - wp.x
                passed_x = (
                    abs(seg_dx) > 18.0
                    and (body_pos.x - wp.x) * seg_dx > 0.0
                    and abs((body_pos.y - wp.y) * float(g_dir)) < 54.0
                )
                if close or passed_x:
                    self.current_wp_idx += 1
                else:
                    break
            idx = clampi(self.current_wp_idx, 0, len(self.waypoints) - 1)
            target = self.waypoints[idx]
            if idx + 1 < len(self.waypoints):
                next_target = self.waypoints[idx + 1]
            # Chase live goal directly when near the end (handles dodging portals)
            if (
                idx >= len(self.waypoints) - 1 and target.distance_to(live_goal) < 140.0
            ) or body_pos.distance_to(live_goal) < 88.0:
                target = live_goal

        dx = target.x - body_pos.x
        dy = (target.y - body_pos.y) * float(g_dir)
        move_dir = 1.0 if dx >= -8.0 else -1.0
        if abs(dx) < 10.0:
            move_dir = 0.0

        want_jump = False
        want_dash = False
        jump_hold = 0.24
        self.status_text = "Advancing"

        # 0. Active overhang escape or unstick override
        if self._overhang_timer > 0.0 and abs(self._overhang_escape_dir) > 0.1:
            move_dir = self._overhang_escape_dir
            self.status_text = "Clearing Ledge"
            # Once we clear the overhang horizontally, hop upward around the ledge lip
            c_cur = clampi(int(math.floor(p_pos.x / TILE_SIZE)), 0, COLS - 1)
            head_y = p_pos.y - 52.0 if g_dir > 0 else p_pos.y + 8.0
            head_r = clampi(int(math.floor(head_y / TILE_SIZE)), 0, ROWS - 1)
            tgt_r = clampi(int(math.floor(target.y / TILE_SIZE)), 0, ROWS - 1)
            step_r = -1 if g_dir > 0 else 1
            blocked_now = False
            rr = head_r
            for _ in range(10):
                if (c_cur, rr) in solid_cells:
                    blocked_now = True
                    break
                if rr == tgt_r or (g_dir > 0 and rr < tgt_r) or (g_dir < 0 and rr > tgt_r):
                    break
                rr += step_r
                if rr < 0 or rr >= ROWS:
                    break
            # Check shoulder corner clearance (player AABB is +-10px)
            edge_c = clampi(int(math.floor((p_pos.x - move_dir * 16.0) / TILE_SIZE)), 0, COLS - 1)
            edge_blocked = (edge_c, head_r) in solid_cells or (
                edge_c,
                clampi(head_r + step_r, 0, ROWS - 1),
            ) in solid_cells
            if not blocked_now and not edge_blocked:
                if on_floor and self._jump_cooldown <= 0.0 and dy < -20.0:
                    want_jump = True
                    jump_hold = 0.30
                if not on_floor and dy < 0.0:
                    # Keep curving past the lip, then stop forcing escape once above target
                    self._overhang_timer = min(self._overhang_timer, 0.22)
        elif self._unstick_timer > 0.0 and abs(self._unstick_dir) > 0.1:
            move_dir = self._unstick_dir
            self.status_text = "Unsticking"

        # 1. Jump if target waypoint is higher relative to gravity (with overhang check)
        if on_floor and dy < -26.0 and self._unstick_timer <= 0.0 and self._overhang_timer <= 0.0:
            if abs(dx) < 92.0:
                esc = self._find_overhang_escape_dir(p_pos, target, next_target, g_dir, solid_cells)
                if abs(esc) > 0.1:
                    self._overhang_escape_dir = esc
                    self._overhang_timer = 0.55
                    move_dir = esc
                    self.status_text = "Clearing Ledge"
            if self._overhang_timer <= 0.0 and self._jump_cooldown <= 0.0:
                want_jump = True
                jump_hold = 0.29 if dy < -65.0 else 0.21
                self.status_text = "Climbing"

        # 2. Lookahead for pits / open TrapFloors ahead (aware of moving platforms & stairs)
        if on_floor and abs(move_dir) > 0.1:
            look_x = p_pos.x + move_dir * 34.0
            foot_probe_y = p_pos.y + (4.0 if g_dir > 0 else -50.0)
            c_ahead = clampi(int(math.floor(look_x / TILE_SIZE)), 0, COLS - 1)
            r_below = clampi(int(math.floor(foot_probe_y / TILE_SIZE)), 0, ROWS - 1)
            has_floor_ahead = (c_ahead, r_below) in solid_cells
            if not has_floor_ahead and (platforms or stairs):
                ref_foot_y = p_pos.y if g_dir > 0 else p_pos.y - 46.0
                has_floor_ahead = self._is_dynamic_surface_under(look_x, ref_foot_y, g_dir, platforms, stairs)
            trap_floor_open = False
            for fl in floors:
                if fl.visible and fl.state != "SOLID":
                    half_w = float(getattr(fl, "width_tiles", 2)) * 20.0 + 18.0
                    if abs(look_x - fl.position.x) < half_w and abs(body_cy - fl.position.y) < 75.0:
                        has_floor_ahead = False
                        trap_floor_open = True
                        break
            descending_near = dy > 68.0 and abs(dx) < 200.0 and not trap_floor_open
            if not has_floor_ahead and not descending_near and self._jump_cooldown <= 0.0:
                want_jump = True
                jump_hold = 0.30 if self._overhang_timer > 0.0 else 0.26
                self.status_text = "Clearing Ledge" if self._overhang_timer > 0.0 else "Clearing Pit"

        # 3. Lookahead for wall ahead (probe body interior, never floor/ceiling row)
        if on_floor and abs(move_dir) > 0.1:
            wall_c = clampi(int(math.floor((p_pos.x + move_dir * 26.0) / TILE_SIZE)), 0, COLS - 1)
            wall_r_low = clampi(int(math.floor((p_pos.y - 14.0) / TILE_SIZE)), 0, ROWS - 1)
            wall_r_high = clampi(int(math.floor((p_pos.y - 34.0) / TILE_SIZE)), 0, ROWS - 1)
            if (
                (wall_c, wall_r_low) in solid_cells or (wall_c, wall_r_high) in solid_cells
            ) and self._jump_cooldown <= 0.0:
                # If clearing a ledge, don't hop back into the ceiling
                if self._overhang_timer <= 0.0:
                    want_jump = True
                    jump_hold = 0.26
                    self.status_text = "Vaulting Wall"
            for wl in walls:
                if not wl.visible:
                    continue
                wdx = (wl.position.x - p_pos.x) * move_dir
                half_h = float(getattr(wl, "height_tiles", 2)) * 20.0 + 24.0
                if 0.0 <= wdx < 68.0 and abs(wl.position.y - body_cy) < half_h:
                    if self._jump_cooldown <= 0.0 and self._overhang_timer <= 0.0:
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

        # 6. Sliding-anchor net-displacement stuck detector (catches vertical bounce loops too)
        if self._progress_wp_idx != self.current_wp_idx or body_pos.distance_to(self._progress_anchor) > 56.0:
            self._progress_anchor = body_pos
            self._progress_timer = 0.0
            self._progress_wp_idx = self.current_wp_idx
        else:
            self._progress_timer += delta
            if self._progress_timer > 1.05:
                self.needs_repath = True
                preferred = -move_dir if abs(move_dir) > 0.1 else (1.0 if dx < 0.0 else -1.0)
                self._unstick_dir = self._pick_open_dir(p_pos, solid_cells, preferred)
                self._unstick_timer = 0.45
                self._overhang_timer = 0.0
                self._progress_timer = 0.35
                move_dir = self._unstick_dir
                if self._jump_cooldown <= 0.0:
                    want_jump = True
                elif self._dash_cooldown <= 0.0:
                    want_dash = True
                self.status_text = "Re-pathing"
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
