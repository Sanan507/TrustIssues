"""Physics-accurate jump-arc reachability verifier on the 32x18 arena tile grid."""

from __future__ import annotations

import heapq
import math
import time
from functools import lru_cache
from typing import Any

from ..config import COLS, ROWS, TILE_SIZE
from ..math_utils import RectF, Vec2, clampi

PLAYER_HALF_W = 10.0
PLAYER_HEIGHT = 46.0
SAFE_MOVE_SPEED = 275.0
SAFE_JUMP_SPEED = 540.0
GRAVITY_ACCEL = 1420.0
MAX_FALL_SPEED = 760.0
SIM_DT = 1.0 / 30.0
MAX_ARC_STEPS = 42

ARC_PRESETS: tuple[Vec2, ...] = (
    Vec2(1.0, 0.0),
    Vec2(-1.0, 0.0),
    Vec2(1.0, -540.0),
    Vec2(-1.0, -540.0),
    Vec2(0.65, -540.0),
    Vec2(-0.65, -540.0),
    Vec2(0.32, -540.0),
    Vec2(-0.32, -540.0),
    Vec2(0.95, -370.0),
    Vec2(-0.95, -370.0),
    Vec2(1.0, -305.0),
    Vec2(-1.0, -305.0),
)


class LevelSolvabilityChecker:
    """A* jump-arc reachability gate verifying every agent decision keeps the stage solvable."""

    @classmethod
    def is_level_solvable(
        cls,
        base_solid_cells: set[tuple[int, int]],
        holes: list[dict[str, Any]],
        walls: list[dict[str, Any]],
        spikes: list[dict[str, Any]],
        spawn_pos: Vec2,
        goal_positions: list[Vec2],
        check_inverted_ceiling: bool = False,
        extra_solid_rects: list[RectF] | None = None,
    ) -> bool:
        res = cls.find_solvable_path(
            base_solid_cells,
            holes,
            walls,
            spikes,
            spawn_pos,
            goal_positions,
            check_inverted_ceiling,
            extra_solid_rects,
        )
        return bool(res["solvable"])

    @classmethod
    def find_solvable_path(
        cls,
        base_solid_cells: set[tuple[int, int]],
        holes: list[dict[str, Any]],
        walls: list[dict[str, Any]],
        spikes: list[dict[str, Any]],
        spawn_pos: Vec2,
        goal_positions: list[Vec2],
        check_inverted_ceiling: bool = False,
        extra_solid_rects: list[RectF] | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        if not goal_positions:
            return {"solvable": False, "path_points": [], "nodes_explored": 0, "elapsed_ms": 0.0}

        effective_solid = cls._build_effective_solid(base_solid_cells, holes)
        spike_rects = [s["rect"] for s in spikes]

        idle_walls: list[RectF] = [w["rect_idle"] for w in walls]
        shifted_walls: list[RectF] = [w["rect_shifted"] for w in walls]
        if extra_solid_rects:
            idle_walls.extend(extra_solid_rects)
            shifted_walls.extend(extra_solid_rects)

        walls_identical = idle_walls == shifted_walls
        res_idle = cls._search_path(effective_solid, idle_walls, spike_rects, spawn_pos, goal_positions, 1)
        if not res_idle["solvable"]:
            return {
                "solvable": False,
                "path_points": [],
                "nodes_explored": int(res_idle["nodes_explored"]),
                "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
            }

        if walls_identical:
            res_shifted = res_idle
            total_nodes = int(res_idle["nodes_explored"])
        else:
            res_shifted = cls._search_path(
                effective_solid, shifted_walls, spike_rects, spawn_pos, goal_positions, 1
            )
            total_nodes = int(res_idle["nodes_explored"]) + int(res_shifted["nodes_explored"])
            if not res_shifted["solvable"]:
                return {
                    "solvable": False,
                    "path_points": [],
                    "nodes_explored": total_nodes,
                    "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
                }

        inverted_pts: list[Vec2] = []
        if check_inverted_ceiling:
            ceil_spawn = Vec2(spawn_pos.x, 80.0)
            res_ci = cls._search_path(
                effective_solid, idle_walls, spike_rects, ceil_spawn, goal_positions, -1
            )
            if not res_ci["solvable"]:
                return {
                    "solvable": False,
                    "path_points": [],
                    "nodes_explored": total_nodes,
                    "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
                }
            if walls_identical:
                res_cs = res_ci
                total_nodes += int(res_ci["nodes_explored"])
            else:
                res_cs = cls._search_path(
                    effective_solid, shifted_walls, spike_rects, ceil_spawn, goal_positions, -1
                )
                total_nodes += int(res_ci["nodes_explored"]) + int(res_cs["nodes_explored"])
                if not res_cs["solvable"]:
                    return {
                        "solvable": False,
                        "path_points": [],
                        "nodes_explored": total_nodes,
                        "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
                    }
            inverted_pts = list(res_cs["path_points"])

        out: dict[str, Any] = {
            "solvable": True,
            "path_points": res_shifted["path_points"],
            "nodes_explored": total_nodes,
            "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
        }
        if check_inverted_ceiling:
            out["inverted_path_points"] = inverted_pts
        return out

    @classmethod
    def find_path_from_current(
        cls,
        base_solid_cells: set[tuple[int, int]],
        holes: list[dict[str, Any]],
        walls: list[dict[str, Any]],
        spikes: list[dict[str, Any]],
        current_feet_pos: Vec2,
        goal_positions: list[Vec2],
        gravity_dir: int = 1,
        extra_solid_rects: list[RectF] | None = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        if not goal_positions:
            return {"solvable": False, "path_points": [], "nodes_explored": 0, "elapsed_ms": 0.0}

        effective_solid = cls._build_effective_solid(base_solid_cells, holes)
        spike_rects = [s["rect"] for s in spikes]
        idle_walls: list[RectF] = [w["rect_idle"] for w in walls]
        shifted_walls: list[RectF] = [w["rect_shifted"] for w in walls]
        if extra_solid_rects:
            idle_walls.extend(extra_solid_rects)
            shifted_walls.extend(extra_solid_rects)

        g_dir = 1 if gravity_dir >= 0 else -1
        start_pt = (
            current_feet_pos
            if g_dir > 0
            else Vec2(current_feet_pos.x, current_feet_pos.y - PLAYER_HEIGHT)
        )
        res = cls._search_path(effective_solid, shifted_walls, spike_rects, start_pt, goal_positions, g_dir)
        total_nodes = int(res["nodes_explored"])
        if not res["solvable"]:
            res_idle = cls._search_path(
                effective_solid, idle_walls, spike_rects, start_pt, goal_positions, g_dir
            )
            total_nodes += int(res_idle["nodes_explored"])
            if res_idle["solvable"]:
                res = res_idle

        return {
            "solvable": bool(res["solvable"]),
            "path_points": list(res["path_points"]) if res["solvable"] else [],
            "nodes_explored": total_nodes,
            "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
        }

    @staticmethod
    def _build_effective_solid(
        base_solid_cells: set[tuple[int, int]],
        holes: list[dict[str, Any]],
    ) -> set[tuple[int, int]]:
        solid = set(base_solid_cells)
        for h in holes:
            c0 = int(h["col"])
            r0 = int(h["row"])
            w = int(h["width"])
            for dc in range(w):
                cc = c0 + dc
                rr = r0
                while rr < ROWS and (cc, rr) in solid:
                    solid.remove((cc, rr))
                    rr += 1
        return solid

    @classmethod
    def _search_path(
        cls,
        solid: set[tuple[int, int]],
        wall_rects: list[RectF],
        spike_rects: list[RectF],
        start_pos: Vec2,
        goal_positions: list[Vec2],
        gravity_dir: int,
    ) -> dict[str, Any]:
        start_cell = cls._find_nearest_standable(solid, wall_rects, spike_rects, start_pos, gravity_dir)
        if start_cell[0] < 0:
            return {"solvable": False, "path_points": [], "nodes_explored": 0}

        result = cls._from_cell(
            frozenset(solid), tuple(wall_rects), tuple(spike_rects), start_cell,
            tuple(goal_positions), gravity_dir
        )
        return {**result, "path_points": list(result["path_points"])}

    @classmethod
    @lru_cache(maxsize=1024)
    def _from_cell(cls, solid, wall_rects, spike_rects, start_cell, goal_positions, gravity_dir):
        goal_rects: list[RectF] = []
        for gp in goal_positions:
            if gravity_dir > 0:
                goal_rects.append(RectF(gp.x - 22.0, gp.y - 64.0, 44.0, 64.0))
            else:
                goal_rects.append(RectF(gp.x - 22.0, gp.y, 44.0, 64.0))

        primary_goal = goal_positions[0]
        visited: set[tuple[int, int]] = {start_cell}
        parent_map: dict[tuple[int, int], tuple[int, int]] = {}
        g_score: dict[tuple[int, int], float] = {start_cell: 0.0}

        # build flat grid and float-tuple bounds once to avoid object allocations in arc simulation
        solid_grid = [False] * (COLS * ROWS)
        for sc, sr in solid:
            if 0 <= sc < COLS and 0 <= sr < ROWS:
                solid_grid[sr * COLS + sc] = True
        wall_boxes = [(wr.x, wr.y, wr.right, wr.bottom) for wr in wall_rects]
        spike_boxes = [(sr.x, sr.y, sr.right, sr.bottom) for sr in spike_rects]
        goal_boxes = [(gr.x, gr.y, gr.right, gr.bottom) for gr in goal_rects]

        solid_grid = bytes(solid_grid)
        wall_boxes = tuple(wall_boxes)
        spike_boxes = tuple(spike_boxes)
        goal_boxes = tuple(goal_boxes)
        start_feet = cls._cell_to_feet(start_cell, gravity_dir)
        counter = 0
        open_heap: list[tuple[float, int, tuple[int, int]]] = [
            (start_feet.distance_to(primary_goal), counter, start_cell)
        ]

        explored = 0
        while open_heap:
            _, _, cur = heapq.heappop(open_heap)
            explored += 1

            cur_feet = cls._cell_to_feet(cur, gravity_dir)
            cx = cur_feet.x
            cy = cur_feet.y
            bx0 = cx - PLAYER_HALF_W
            bx1 = cx + PLAYER_HALF_W
            by0 = cy - PLAYER_HEIGHT if gravity_dir > 0 else cy + 1.0
            by1 = cy - 1.0 if gravity_dir > 0 else cy + PLAYER_HEIGHT
            for gx0, gy0, gx1, gy1 in goal_boxes:
                if bx0 < gx1 and bx1 > gx0 and by0 < gy1 and by1 > gy0:
                    return {
                        "solvable": True,
                        "path_points": cls._reconstruct_path(cur, parent_map, gravity_dir, primary_goal),
                        "nodes_explored": explored,
                    }

            cur_g = g_score.get(cur, 0.0)

            # 1. Walk left & right on same row
            for dc in (-1, 1):
                nc = cur[0] + dc
                next_cell = (nc, cur[1])
                if next_cell not in visited and cls._is_standable_fast(
                    solid_grid, wall_boxes, spike_boxes, nc, cur[1], gravity_dir
                ):
                    mid_x = (float(cur[0]) + float(nc)) * 0.5 * TILE_SIZE + TILE_SIZE * 0.5
                    mbx0 = mid_x - PLAYER_HALF_W
                    mbx1 = mid_x + PLAYER_HALF_W
                    mby0 = cy - PLAYER_HEIGHT if gravity_dir > 0 else cy + 1.0
                    mby1 = cy - 1.0 if gravity_dir > 0 else cy + PLAYER_HEIGHT
                    if not cls._hits_solid_fast(
                        solid_grid, wall_boxes, mbx0, mby0, mbx1, mby1
                    ) and not cls._hits_boxes_fast(spike_boxes, mbx0, mby0, mbx1, mby1):
                        visited.add(next_cell)
                        parent_map[next_cell] = cur
                        ng = cur_g + TILE_SIZE
                        g_score[next_cell] = ng
                        nf = ng + 2.2 * cls._cell_to_feet(next_cell, gravity_dir).distance_to(primary_goal)
                        counter += 1
                        heapq.heappush(open_heap, (nf, counter, next_cell))

            # 2. Simulate jump & fall arcs
            left_edge_open = (
                not cls._is_standable_fast(
                    solid_grid, wall_boxes, spike_boxes, cur[0] - 1, cur[1], gravity_dir
                )
                and (cur[0] - 1, cur[1]) not in solid
            )
            right_edge_open = (
                not cls._is_standable_fast(
                    solid_grid, wall_boxes, spike_boxes, cur[0] + 1, cur[1], gravity_dir
                )
                and (cur[0] + 1, cur[1]) not in solid
            )

            for preset in ARC_PRESETS:
                if preset.y == 0.0:
                    if preset.x > 0.0 and not right_edge_open:
                        continue
                    if preset.x < 0.0 and not left_edge_open:
                        continue
                start_points = [cur_feet]
                if preset.x < 0.0 and left_edge_open:
                    ex = cx - 16.0
                    ebx0 = ex - PLAYER_HALF_W
                    ebx1 = ex + PLAYER_HALF_W
                    if not cls._hits_solid_fast(
                        solid_grid, wall_boxes, ebx0, by0, ebx1, by1
                    ) and not cls._hits_boxes_fast(spike_boxes, ebx0, by0, ebx1, by1):
                        start_points.append(Vec2(ex, cy))
                elif preset.x > 0.0 and right_edge_open:
                    ex = cx + 16.0
                    ebx0 = ex - PLAYER_HALF_W
                    ebx1 = ex + PLAYER_HALF_W
                    if not cls._hits_solid_fast(
                        solid_grid, wall_boxes, ebx0, by0, ebx1, by1
                    ) and not cls._hits_boxes_fast(spike_boxes, ebx0, by0, ebx1, by1):
                        start_points.append(Vec2(ex, cy))

                ivx = preset.x * SAFE_MOVE_SPEED
                ivy = preset.y * float(gravity_dir)
                for sp_feet in start_points:
                    landed = cls._cached_arc(
                        solid_grid,
                        wall_boxes,
                        spike_boxes,
                        goal_boxes,
                        sp_feet.x,
                        sp_feet.y,
                        ivx,
                        ivy,
                        gravity_dir,
                    )
                    if landed[0] == -999:
                        return {
                            "solvable": True,
                            "path_points": cls._reconstruct_path(cur, parent_map, gravity_dir, primary_goal),
                            "nodes_explored": explored,
                        }
                    if landed[0] >= 0 and landed not in visited:
                        visited.add(landed)
                        parent_map[landed] = cur
                        land_feet = cls._cell_to_feet(landed, gravity_dir)
                        ng = cur_g + cur_feet.distance_to(land_feet)
                        g_score[landed] = ng
                        nf = ng + 2.2 * land_feet.distance_to(primary_goal)
                        counter += 1
                        heapq.heappush(open_heap, (nf, counter, landed))

        return {"solvable": False, "path_points": [], "nodes_explored": explored}

    @classmethod
    def _reconstruct_path(
        cls,
        end_cell: tuple[int, int],
        parent_map: dict[tuple[int, int], tuple[int, int]],
        gravity_dir: int,
        goal_pos: Vec2,
    ) -> list[Vec2]:
        cells: list[tuple[int, int]] = []
        cur = end_cell
        for _ in range(256):
            cells.append(cur)
            if cur not in parent_map:
                break
            cur = parent_map[cur]
        cells.reverse()

        y_off = -22.0 if gravity_dir > 0 else 22.0
        pts = [cls._cell_to_feet(c, gravity_dir) + Vec2(0.0, y_off) for c in cells]
        pts.append(goal_pos + Vec2(0.0, y_off))
        return pts

    @classmethod
    @lru_cache(maxsize=32768)
    def _cached_arc(cls, grid, walls, spikes, goals, x, y, vx, vy, gravity):
        return cls._simulate_arc_fast(grid, walls, spikes, goals, x, y, vx, vy, gravity)

    @classmethod
    def _simulate_arc_fast(
        cls,
        solid_grid: list[bool],
        wall_boxes: list[tuple[float, float, float, float]],
        spike_boxes: list[tuple[float, float, float, float]],
        goal_boxes: list[tuple[float, float, float, float]],
        px: float,
        py: float,
        vx: float,
        vy: float,
        gravity_dir: int,
    ) -> tuple[int, int]:
        g_step = GRAVITY_ACCEL * float(gravity_dir) * SIM_DT
        g_pos = gravity_dir > 0
        dx = vx * SIM_DT
        half_w = PLAYER_HALF_W
        p_h = PLAYER_HEIGHT
        inv_tile = 1.0 / TILE_SIZE
        cols = COLS
        cols_m1 = COLS - 1
        rows_m1 = ROWS - 1
        max_fall = MAX_FALL_SPEED
        has_walls = bool(wall_boxes)
        has_spikes = bool(spike_boxes)
        has_goals = bool(goal_boxes)
        max_steps = MAX_ARC_STEPS

        for _ in range(max_steps):
            vy += g_step
            if g_pos:
                if vy > max_fall:
                    vy = max_fall
            elif vy < -max_fall:
                vy = -max_fall

            next_x = px + dx
            if g_pos:
                by0 = py - p_h
                by1 = py - 1.0
            else:
                by0 = py + 1.0
                by1 = py + p_h

            # Inline horizontal solid check
            x0 = next_x - half_w
            x1 = next_x + half_w
            c0 = int(x0 * inv_tile)
            c1 = int((x1 - 0.1) * inv_tile)
            r0 = int(by0 * inv_tile)
            r1 = int((by1 - 0.1) * inv_tile)
            if c0 < 0:
                c0 = 0
            if c1 > cols_m1:
                c1 = cols_m1
            if r0 < 0:
                r0 = 0
            if r1 > rows_m1:
                r1 = rows_m1
            hit_x = False
            for r in range(r0, r1 + 1):
                row_off = r * cols
                for c in range(c0, c1 + 1):
                    if solid_grid[row_off + c]:
                        hit_x = True
                        break
                if hit_x:
                    break
            if not hit_x and has_walls:
                for wx0, wy0, wx1, wy1 in wall_boxes:
                    if x0 < wx1 and x1 > wx0 and by0 < wy1 and by1 > wy0:
                        hit_x = True
                        break
            if not hit_x:
                px = next_x

            bx0 = px - half_w
            bx1 = px + half_w
            if has_spikes:
                for sx0, sy0, sx1, sy1 in spike_boxes:
                    if bx0 < sx1 and bx1 > sx0 and by0 < sy1 and by1 > sy0:
                        return (-1, -1)
            if has_goals:
                for gx0, gy0, gx1, gy1 in goal_boxes:
                    if bx0 < gx1 and bx1 > gx0 and by0 < gy1 and by1 > gy0:
                        return (-999, -999)

            prev_y = py
            next_y = py + vy * SIM_DT
            if g_pos:
                nby0 = next_y - p_h
                nby1 = next_y - 1.0
            else:
                nby0 = next_y + 1.0
                nby1 = next_y + p_h

            # Inline vertical solid check
            vc0 = int(bx0 * inv_tile)
            vc1 = int((bx1 - 0.1) * inv_tile)
            vr0 = int(nby0 * inv_tile)
            vr1 = int((nby1 - 0.1) * inv_tile)
            if vc0 < 0:
                vc0 = 0
            if vc1 > cols_m1:
                vc1 = cols_m1
            if vr0 < 0:
                vr0 = 0
            if vr1 > rows_m1:
                vr1 = rows_m1
            hit_y = False
            for r in range(vr0, vr1 + 1):
                row_off = r * cols
                for c in range(vc0, vc1 + 1):
                    if solid_grid[row_off + c]:
                        hit_y = True
                        break
                if hit_y:
                    break
            if not hit_y and has_walls:
                for wx0, wy0, wx1, wy1 in wall_boxes:
                    if bx0 < wx1 and bx1 > wx0 and nby0 < wy1 and nby1 > wy0:
                        hit_y = True
                        break

            if hit_y:
                if (vy >= 0.0) if g_pos else (vy <= 0.0):
                    return cls._snap_landing_cell_fast(
                        solid_grid, wall_boxes, spike_boxes, px, prev_y, next_y, gravity_dir
                    )
                vy = 0.0
            else:
                py = next_y

            if py > 735.0 or py < -40.0 or px < 20.0 or px > 1260.0:
                return (-1, -1)

            if g_pos:
                cby0 = py - p_h
                cby1 = py - 1.0
            else:
                cby0 = py + 1.0
                cby1 = py + p_h
            if has_spikes:
                for sx0, sy0, sx1, sy1 in spike_boxes:
                    if bx0 < sx1 and bx1 > sx0 and cby0 < sy1 and cby1 > sy0:
                        return (-1, -1)
            if has_goals:
                for gx0, gy0, gx1, gy1 in goal_boxes:
                    if bx0 < gx1 and bx1 > gx0 and cby0 < gy1 and cby1 > gy0:
                        return (-999, -999)

        return (-1, -1)

    @classmethod
    def _snap_landing_cell_fast(
        cls,
        solid_grid: list[bool],
        wall_boxes: list[tuple[float, float, float, float]],
        spike_boxes: list[tuple[float, float, float, float]],
        px: float,
        prev_y: float,
        next_y: float,
        gravity_dir: int,
    ) -> tuple[int, int]:
        c_center = clampi(int(math.floor(px / TILE_SIZE)), 1, COLS - 2)
        c_left = clampi(int(math.floor((px - PLAYER_HALF_W) / TILE_SIZE)), 1, COLS - 2)
        c_right = clampi(int(math.floor((px + PLAYER_HALF_W) / TILE_SIZE)), 1, COLS - 2)
        col_order = [c_center]
        if c_left != c_center:
            col_order.append(c_left)
        if c_right not in (c_center, c_left):
            col_order.append(c_right)

        if gravity_dir > 0:
            r = clampi(int(math.floor(next_y / TILE_SIZE)), 1, ROWS - 1)
            for try_r in (r, r - 1, r + 1):
                top_y = float(try_r) * TILE_SIZE
                if prev_y - 8.0 <= top_y <= next_y + 24.0:
                    for try_c in col_order:
                        if cls._is_standable_fast(solid_grid, wall_boxes, spike_boxes, try_c, try_r, 1):
                            return (try_c, try_r)
        else:
            r = clampi(int(math.floor((next_y - 1.0) / TILE_SIZE)), 0, ROWS - 2)
            for try_r in (r, r + 1, r - 1):
                bot_y = float(try_r + 1) * TILE_SIZE
                if next_y - 24.0 <= bot_y <= prev_y + 8.0:
                    for try_c in col_order:
                        if cls._is_standable_fast(solid_grid, wall_boxes, spike_boxes, try_c, try_r, -1):
                            return (try_c, try_r)
        return (-1, -1)

    @classmethod
    def _is_standable_fast(
        cls,
        solid_grid: list[bool],
        wall_boxes: list[tuple[float, float, float, float]],
        spike_boxes: list[tuple[float, float, float, float]],
        c: int,
        r: int,
        gravity_dir: int,
    ) -> bool:
        if c <= 0 or c >= COLS - 1 or r < 0 or r >= ROWS:
            return False
        has_surface = solid_grid[r * COLS + c]
        if not has_surface:
            tx0 = float(c) * TILE_SIZE + 4.0
            ty0 = float(r) * TILE_SIZE + 2.0
            tx1 = tx0 + TILE_SIZE - 8.0
            ty1 = ty0 + TILE_SIZE - 4.0
            for wx0, wy0, wx1, wy1 in wall_boxes:
                if tx0 < wx1 and tx1 > wx0 and ty0 < wy1 and ty1 > wy0:
                    has_surface = True
                    break
        if not has_surface:
            return False

        fx = (float(c) + 0.5) * TILE_SIZE
        fy = float(r) * TILE_SIZE if gravity_dir > 0 else float(r + 1) * TILE_SIZE
        bx0 = fx - PLAYER_HALF_W
        bx1 = fx + PLAYER_HALF_W
        by0 = fy - PLAYER_HEIGHT if gravity_dir > 0 else fy + 1.0
        by1 = fy - 1.0 if gravity_dir > 0 else fy + PLAYER_HEIGHT
        if cls._hits_solid_fast(solid_grid, wall_boxes, bx0, by0, bx1, by1):
            return False
        if cls._hits_boxes_fast(spike_boxes, bx0, by0, bx1, by1):
            return False
        return True

    @staticmethod
    def _hits_solid_fast(
        solid_grid: list[bool],
        wall_boxes: list[tuple[float, float, float, float]],
        x0: float,
        y0: float,
        x1: float,
        y1: float,
    ) -> bool:
        inv_tile = 1.0 / TILE_SIZE
        c0 = int(x0 * inv_tile)
        c1 = int((x1 - 0.1) * inv_tile)
        r0 = int(y0 * inv_tile)
        r1 = int((y1 - 0.1) * inv_tile)
        if c0 < 0:
            c0 = 0
        if c1 >= COLS:
            c1 = COLS - 1
        if r0 < 0:
            r0 = 0
        if r1 >= ROWS:
            r1 = ROWS - 1
        for r in range(r0, r1 + 1):
            row_off = r * COLS
            for c in range(c0, c1 + 1):
                if solid_grid[row_off + c]:
                    return True
        for wx0, wy0, wx1, wy1 in wall_boxes:
            if x0 < wx1 and x1 > wx0 and y0 < wy1 and y1 > wy0:
                return True
        return False

    @staticmethod
    def _hits_boxes_fast(
        boxes: list[tuple[float, float, float, float]],
        x0: float,
        y0: float,
        x1: float,
        y1: float,
    ) -> bool:
        for bx0, by0, bx1, by1 in boxes:
            if x0 < bx1 and x1 > bx0 and y0 < by1 and y1 > by0:
                return True
        return False

    @classmethod
    def _simulate_arc(
        cls,
        solid: set[tuple[int, int]],
        wall_rects: list[RectF],
        spike_rects: list[RectF],
        goal_rects: list[RectF],
        start_feet: Vec2,
        init_vel: Vec2,
        gravity_dir: int,
    ) -> tuple[int, int]:
        px, py = start_feet.x, start_feet.y
        vx, vy = init_vel.x, init_vel.y

        for _ in range(MAX_ARC_STEPS):
            vy += GRAVITY_ACCEL * float(gravity_dir) * SIM_DT
            if gravity_dir > 0:
                vy = min(vy, MAX_FALL_SPEED)
            else:
                vy = max(vy, -MAX_FALL_SPEED)

            next_x = px + vx * SIM_DT
            h_box = cls._player_aabb(Vec2(next_x, py), gravity_dir)
            if not cls._hits_solid(solid, wall_rects, h_box):
                px = next_x

            mid_box = cls._player_aabb(Vec2(px, py), gravity_dir)
            if cls._hits_hazard(spike_rects, mid_box):
                return (-1, -1)
            for gr in goal_rects:
                if mid_box.intersects(gr):
                    return (-999, -999)

            prev_y = py
            next_y = py + vy * SIM_DT
            v_box = cls._player_aabb(Vec2(px, next_y), gravity_dir)
            if cls._hits_solid(solid, wall_rects, v_box):
                if vy * float(gravity_dir) >= 0.0:
                    return cls._snap_landing_cell(
                        solid, wall_rects, spike_rects, px, prev_y, next_y, gravity_dir
                    )
                vy = 0.0
            else:
                py = next_y

            if py > 735.0 or py < -40.0 or px < 20.0 or px > 1260.0:
                return (-1, -1)

            cur_box = cls._player_aabb(Vec2(px, py), gravity_dir)
            if cls._hits_hazard(spike_rects, cur_box):
                return (-1, -1)
            for gr in goal_rects:
                if cur_box.intersects(gr):
                    return (-999, -999)

        return (-1, -1)

    @classmethod
    def _snap_landing_cell(
        cls,
        solid: set[tuple[int, int]],
        wall_rects: list[RectF],
        spike_rects: list[RectF],
        px: float,
        prev_y: float,
        next_y: float,
        gravity_dir: int,
    ) -> tuple[int, int]:
        c_center = clampi(int(math.floor(px / TILE_SIZE)), 1, COLS - 2)
        c_left = clampi(int(math.floor((px - PLAYER_HALF_W) / TILE_SIZE)), 1, COLS - 2)
        c_right = clampi(int(math.floor((px + PLAYER_HALF_W) / TILE_SIZE)), 1, COLS - 2)
        col_order = [c_center]
        if c_left != c_center:
            col_order.append(c_left)
        if c_right not in (c_center, c_left):
            col_order.append(c_right)

        if gravity_dir > 0:
            r = clampi(int(math.floor(next_y / TILE_SIZE)), 1, ROWS - 1)
            for try_r in (r, r - 1, r + 1):
                top_y = float(try_r) * TILE_SIZE
                if prev_y - 8.0 <= top_y <= next_y + 24.0:
                    for try_c in col_order:
                        if cls._is_standable(solid, wall_rects, spike_rects, try_c, try_r, 1):
                            return (try_c, try_r)
        else:
            r = clampi(int(math.floor((next_y - 1.0) / TILE_SIZE)), 0, ROWS - 2)
            for try_r in (r, r + 1, r - 1):
                bot_y = float(try_r + 1) * TILE_SIZE
                if next_y - 24.0 <= bot_y <= prev_y + 8.0:
                    for try_c in col_order:
                        if cls._is_standable(solid, wall_rects, spike_rects, try_c, try_r, -1):
                            return (try_c, try_r)
        return (-1, -1)

    @classmethod
    def _find_nearest_standable(
        cls,
        solid: set[tuple[int, int]],
        wall_rects: list[RectF],
        spike_rects: list[RectF],
        pos: Vec2,
        gravity_dir: int,
    ) -> tuple[int, int]:
        c = clampi(int(math.floor(pos.x / TILE_SIZE)), 1, COLS - 2)
        base_r = clampi(int(math.floor(pos.y / TILE_SIZE)), 0, ROWS - 1)
        if gravity_dir < 0:
            base_r = 1
        for dr in (0, 1, -1, 2, -2):
            for dc in (0, 1, -1):
                tc = clampi(c + dc, 1, COLS - 2)
                tr = clampi(base_r + dr, 0, ROWS - 1)
                if cls._is_standable(solid, wall_rects, spike_rects, tc, tr, gravity_dir):
                    return (tc, tr)
        return (-1, -1)

    @classmethod
    def _is_standable(
        cls,
        solid: set[tuple[int, int]],
        wall_rects: list[RectF],
        spike_rects: list[RectF],
        c: int,
        r: int,
        gravity_dir: int,
    ) -> bool:
        if c <= 0 or c >= COLS - 1 or r < 0 or r >= ROWS:
            return False
        has_surface = (c, r) in solid
        if not has_surface:
            tile_rect = RectF(
                float(c) * TILE_SIZE + 4.0,
                float(r) * TILE_SIZE + 2.0,
                TILE_SIZE - 8.0,
                TILE_SIZE - 4.0,
            )
            for wr in wall_rects:
                if wr.intersects(tile_rect):
                    has_surface = True
                    break
        if not has_surface:
            return False

        feet = cls._cell_to_feet((c, r), gravity_dir)
        pbox = cls._player_aabb(feet, gravity_dir)
        if cls._hits_solid(solid, wall_rects, pbox):
            return False
        if cls._hits_hazard(spike_rects, pbox):
            return False
        return True

    @staticmethod
    def _cell_to_feet(cell: tuple[int, int], gravity_dir: int) -> Vec2:
        x = (float(cell[0]) + 0.5) * TILE_SIZE
        y = float(cell[1]) * TILE_SIZE if gravity_dir > 0 else float(cell[1] + 1) * TILE_SIZE
        return Vec2(x, y)

    @staticmethod
    def _player_aabb(feet: Vec2, gravity_dir: int) -> RectF:
        if gravity_dir > 0:
            return RectF(
                feet.x - PLAYER_HALF_W, feet.y - PLAYER_HEIGHT, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT - 1.0
            )
        return RectF(feet.x - PLAYER_HALF_W, feet.y + 1.0, PLAYER_HALF_W * 2.0, PLAYER_HEIGHT - 1.0)

    @staticmethod
    def _hits_solid(solid: set[tuple[int, int]], wall_rects: list[RectF], box: RectF) -> bool:
        c0 = clampi(int(math.floor(box.x / TILE_SIZE)), 0, COLS - 1)
        c1 = clampi(int(math.floor((box.x + box.w - 0.1) / TILE_SIZE)), 0, COLS - 1)
        r0 = clampi(int(math.floor(box.y / TILE_SIZE)), 0, ROWS - 1)
        r1 = clampi(int(math.floor((box.y + box.h - 0.1) / TILE_SIZE)), 0, ROWS - 1)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (c, r) in solid:
                    return True
        for wr in wall_rects:
            if wr.intersects(box):
                return True
        return False

    @staticmethod
    def _hits_hazard(spike_rects: list[RectF], box: RectF) -> bool:
        return any(sr.intersects(box) for sr in spike_rects)
