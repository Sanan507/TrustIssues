"""Kalman-filtered player state estimator and physics-accurate trajectory projector."""

from __future__ import annotations

import math

from ..config import COLS, ROWS, TILE_SIZE
from ..math_utils import Vec2, clamp, clampi, signf

GRAVITY_ACCEL = 1420.0
MAX_FALL_SPEED = 770.0


class PlayerPredictor:
    """Predicts player position, velocity, jump arc, and landing spot via Kalman filter."""

    def __init__(self) -> None:
        self.est_pos: Vec2 = Vec2(0.0, 0.0)
        self.est_vel: Vec2 = Vec2(0.0, 0.0)
        self._initialized: bool = False
        self._p_pos: float = 16.0
        self._p_vel: float = 64.0
        self.kalman_gain_pos: float = 0.0
        self.kalman_gain_vel: float = 0.0
        self.innovation_px: float = 0.0

        self.predicted_points: list[Vec2] = []
        self.predicted_landing: Vec2 = Vec2(0.0, 0.0)
        self.has_landing: bool = False
        self.is_airborne: bool = False
        self.is_jump_committed: bool = False
        self.time_to_landing: float = 0.0
        self.gravity_dir: int = 1

    def reset(self, pos: Vec2) -> None:
        self.est_pos = pos
        self.est_vel = Vec2(0.0, 0.0)
        self._p_pos = 16.0
        self._p_vel = 64.0
        self.kalman_gain_pos = 0.0
        self.kalman_gain_vel = 0.0
        self.innovation_px = 0.0
        self._initialized = True
        self.predicted_points = []
        self.predicted_landing = pos
        self.has_landing = False
        self.is_airborne = False
        self.is_jump_committed = False
        self.time_to_landing = 0.0

    def update_and_predict(
        self,
        meas_pos: Vec2,
        meas_vel: Vec2,
        on_floor: bool,
        g_dir: int,
        delta: float,
        solid_cells: set[tuple[int, int]],
    ) -> None:
        self.gravity_dir = g_dir
        dt = clamp(delta, 0.004, 0.05)

        if not self._initialized or meas_pos.distance_to(self.est_pos) > 140.0:
            self.reset(meas_pos)
            self.est_vel = meas_vel
        else:
            pred_pos = self.est_pos + self.est_vel * dt
            pred_vy = self.est_vel.y + (GRAVITY_ACCEL * float(g_dir) * dt if not on_floor else 0.0)
            pred_vel = Vec2(self.est_vel.x, pred_vy)
            self._p_pos += 18.0 * dt
            self._p_vel += 95.0 * dt

            r_pos = 1.4
            r_vel = 8.0
            k_pos = self._p_pos / (self._p_pos + r_pos)
            k_vel = self._p_vel / (self._p_vel + r_vel)

            innovation = meas_pos - pred_pos
            self.kalman_gain_pos = k_pos
            self.kalman_gain_vel = k_vel
            self.innovation_px = innovation.length()

            self.est_pos = pred_pos + innovation * k_pos
            self.est_vel = pred_vel + (meas_vel - pred_vel) * k_vel
            self._p_pos = (1.0 - k_pos) * self._p_pos
            self._p_vel = (1.0 - k_vel) * self._p_vel

        self.is_airborne = not on_floor
        self.is_jump_committed = self.is_airborne and (
            abs(self.est_vel.x) > 55.0 or abs(self.est_vel.y) > 80.0
        )

        # Project future trajectory arc over ~0.67s (20 steps @ 30Hz)
        self.predicted_points = [self.est_pos]
        self.has_landing = False
        self.predicted_landing = self.est_pos
        self.time_to_landing = 0.0

        sim_x, sim_y = self.est_pos.x, self.est_pos.y
        sim_vx, sim_vy = self.est_vel.x, self.est_vel.y
        sim_dt = 1.0 / 30.0
        sim_on_floor = on_floor

        for step in range(1, 21):
            if not sim_on_floor:
                g_mult = 1.0
                if abs(sim_vy) < 95.0:
                    g_mult = 0.62
                elif sim_vy * float(g_dir) > 0.0:
                    g_mult = 1.12
                sim_vy += GRAVITY_ACCEL * g_mult * float(g_dir) * sim_dt
                if g_dir > 0:
                    sim_vy = min(sim_vy, MAX_FALL_SPEED)
                else:
                    sim_vy = max(sim_vy, -MAX_FALL_SPEED)
            else:
                foot_c = clampi(int(math.floor(sim_x / TILE_SIZE)), 0, COLS - 1)
                below_r = clampi(
                    int(math.floor((sim_y + (2.0 if g_dir > 0 else -48.0)) / TILE_SIZE)),
                    0,
                    ROWS - 1,
                )
                if (foot_c, below_r) not in solid_cells:
                    sim_on_floor = False

            next_x = sim_x + sim_vx * sim_dt
            next_y = sim_y + sim_vy * sim_dt

            if abs(sim_vx) > 1e-4:
                h_c = clampi(int(math.floor((next_x + signf(sim_vx) * 10.0) / TILE_SIZE)), 0, COLS - 1)
                h_r_low = clampi(int(math.floor((sim_y - 12.0) / TILE_SIZE)), 0, ROWS - 1)
                h_r_high = clampi(int(math.floor((sim_y - 34.0) / TILE_SIZE)), 0, ROWS - 1)
                if (h_c, h_r_low) in solid_cells or (h_c, h_r_high) in solid_cells:
                    sim_vx = 0.0
                else:
                    sim_x = next_x

            v_c = clampi(int(math.floor(sim_x / TILE_SIZE)), 0, COLS - 1)
            moving_down = sim_vy > 0.0 or (sim_vy == 0.0 and g_dir > 0)
            probe_y = next_y + 1.0 if moving_down else next_y - 46.0
            v_r = clampi(int(math.floor(probe_y / TILE_SIZE)), 0, ROWS - 1)
            if (v_c, v_r) in solid_cells:
                if moving_down:
                    sim_y = float(v_r) * TILE_SIZE
                    sim_vy = 0.0
                    if g_dir > 0:
                        if not self.has_landing and self.is_airborne:
                            self.has_landing = True
                            self.predicted_landing = Vec2(sim_x, sim_y)
                            self.time_to_landing = float(step) * sim_dt
                        sim_on_floor = True
                else:
                    sim_y = float(v_r + 1) * TILE_SIZE + 46.0
                    sim_vy = 0.0
                    if g_dir < 0:
                        if not self.has_landing and self.is_airborne:
                            self.has_landing = True
                            self.predicted_landing = Vec2(sim_x, sim_y)
                            self.time_to_landing = float(step) * sim_dt
                        sim_on_floor = True
            else:
                sim_y = next_y

            pt = Vec2(sim_x, sim_y)
            self.predicted_points.append(pt)
            if sim_y > 750.0 or sim_y < -50.0:
                break

        if not self.has_landing and self.predicted_points:
            idx = min(10, len(self.predicted_points) - 1)
            self.predicted_landing = self.predicted_points[idx]
            self.time_to_landing = float(idx) * sim_dt

    def predicted_pos_at(self, seconds_ahead: float) -> Vec2:
        if not self.predicted_points:
            return self.est_pos
        idx = clampi(int(round(seconds_ahead * 30.0)), 0, len(self.predicted_points) - 1)
        return self.predicted_points[idx]
