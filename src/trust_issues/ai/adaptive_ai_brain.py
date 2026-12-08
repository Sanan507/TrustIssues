"""Houses the four adaptive AI learning and decision algorithms for the Trap Squad:
1. Spike Traps: Thompson Sampling (Beta posterior over timing arms)
2. Manipulator Walls: Genetic Algorithm (evolves wall strategy genomes across attempts)
3. Moving Platforms: Fuzzy Logic controller conditioned on Kalman-predicted jump arc
4. Stair Manipulators: Monte Carlo Tree Search (UCB1) over discrete stair configs
"""

from __future__ import annotations

import math
import random
from typing import Any

from ..math_utils import Vec2, clamp, clampi, signf
from .player_predictor import PlayerPredictor


class AdaptiveAIBrain:
    """Stateless AI algorithm suite operating on per-level memory dictionaries."""

    SPIKE_ARMS: list[dict[str, Any]] = [
        {
            "id": 0,
            "name": "Preempt",
            "lead_time": 0.28,
            "range_mult": 1.15,
            "telegraph_mult": 0.92,
            "air_bias": 0.0,
        },
        {
            "id": 1,
            "name": "Ambush",
            "lead_time": 0.16,
            "range_mult": 1.00,
            "telegraph_mult": 1.00,
            "air_bias": 0.0,
        },
        {
            "id": 2,
            "name": "LateBait",
            "lead_time": 0.06,
            "range_mult": 0.84,
            "telegraph_mult": 0.86,
            "air_bias": 0.0,
        },
        {
            "id": 3,
            "name": "ApexCatch",
            "lead_time": 0.24,
            "range_mult": 1.08,
            "telegraph_mult": 0.95,
            "air_bias": 1.0,
        },
    ]

    STAIR_CONFIGS: list[dict[str, Any]] = [
        {
            "id": 0,
            "name": "Full Steps",
            "steps": [
                {"active": True, "offset": Vec2(0.0, 0.0)},
                {"active": True, "offset": Vec2(0.0, 0.0)},
                {"active": True, "offset": Vec2(0.0, 0.0)},
            ],
        },
        {
            "id": 1,
            "name": "Mid-Gap",
            "steps": [
                {"active": True, "offset": Vec2(0.0, 0.0)},
                {"active": False, "offset": Vec2(0.0, 18.0)},
                {"active": True, "offset": Vec2(0.0, 0.0)},
            ],
        },
        {
            "id": 2,
            "name": "High-Shift",
            "steps": [
                {"active": True, "offset": Vec2(0.0, -14.0)},
                {"active": True, "offset": Vec2(12.0, 0.0)},
                {"active": True, "offset": Vec2(0.0, -16.0)},
            ],
        },
        {
            "id": 3,
            "name": "Drop-Lead",
            "steps": [
                {"active": False, "offset": Vec2(0.0, 18.0)},
                {"active": True, "offset": Vec2(-8.0, -8.0)},
                {"active": True, "offset": Vec2(0.0, 0.0)},
            ],
        },
        {
            "id": 4,
            "name": "Staggered",
            "steps": [
                {"active": True, "offset": Vec2(-10.0, 0.0)},
                {"active": True, "offset": Vec2(14.0, -12.0)},
                {"active": False, "offset": Vec2(0.0, 18.0)},
            ],
        },
    ]

    @classmethod
    def ensure_level_memory(
        cls,
        mem: dict[str, dict[str, Any]],
        level_num: int,
        rng: random.Random | None = None,
    ) -> dict[str, Any]:
        r = rng or random
        key = str(level_num)
        if key not in mem:
            arms = [{"alpha": 1.2, "beta": 1.2, "pulls": 0, "hits": 0} for _ in cls.SPIKE_ARMS]
            pop = [
                {
                    "range_mult": r.uniform(0.82, 1.22),
                    "telegraph_scale": r.uniform(0.86, 1.12),
                    "combo_weight": r.uniform(0.4, 1.6),
                    "lead_time": r.uniform(0.08, 0.28),
                    "fitness": 0.5,
                }
                for _ in range(6)
            ]
            mem[key] = {
                "spike_arms": arms,
                "active_spike_arm": 1,
                "last_spike_sample": 0.5,
                "wall_gen": 1,
                "wall_pop": pop,
                "active_wall_idx": 0,
                "wall_best_fitness": 0.5,
                "total_attempts": 0,
            }
        return mem[key]

    # ------------------------------------------------------------------
    # 1. SPIKE THOMPSON SAMPLING
    # ------------------------------------------------------------------
    @classmethod
    def select_spike_arm(
        cls,
        level_mem: dict[str, Any],
        rng: random.Random | None = None,
    ) -> dict[str, Any]:
        r = rng or random
        arms: list[dict[str, Any]] = level_mem["spike_arms"]
        best_idx = 0
        best_sample = -1.0
        for i, arm in enumerate(arms):
            sample = cls._sample_beta(float(arm["alpha"]), float(arm["beta"]), r)
            if sample > best_sample:
                best_sample = sample
                best_idx = i
        level_mem["active_spike_arm"] = best_idx
        level_mem["last_spike_sample"] = best_sample
        arms[best_idx]["pulls"] = int(arms[best_idx]["pulls"]) + 1
        return cls.SPIKE_ARMS[best_idx]

    @staticmethod
    def reward_spike_arm(level_mem: dict[str, Any], success_weight: float) -> None:
        idx = int(level_mem.get("active_spike_arm", 0))
        arms: list[dict[str, Any]] = level_mem["spike_arms"]
        if idx < 0 or idx >= len(arms):
            return
        arm = arms[idx]
        if success_weight > 0.0:
            arm["alpha"] = min(30.0, float(arm["alpha"]) + success_weight)
            if success_weight >= 0.8:
                arm["hits"] = int(arm["hits"]) + 1
        else:
            arm["beta"] = min(30.0, float(arm["beta"]) + abs(success_weight))

    @classmethod
    def _sample_beta(cls, alpha: float, beta: float, rng: random.Random) -> float:
        x = cls._sample_gamma(max(0.2, alpha), rng)
        y = cls._sample_gamma(max(0.2, beta), rng)
        if x + y <= 1e-5:
            return 0.5
        return clamp(x / (x + y), 0.0, 1.0)

    @classmethod
    def _sample_gamma(cls, shape: float, rng: random.Random) -> float:
        if shape < 1.0:
            u = max(1e-4, rng.random())
            return cls._sample_gamma(shape + 1.0, rng) * (u ** (1.0 / shape))
        d = shape - 1.0 / 3.0
        c = 1.0 / math.sqrt(9.0 * d)
        for _ in range(16):
            z = cls._sample_normal(rng)
            v = 1.0 + c * z
            if v <= 0.0:
                continue
            v = v * v * v
            u = max(1e-4, rng.random())
            if u < 1.0 - 0.0331 * (z * z) * (z * z):
                return d * v
            if math.log(u) < 0.5 * z * z + d * (1.0 - v + math.log(v)):
                return d * v
        return max(0.1, shape)

    @staticmethod
    def _sample_normal(rng: random.Random) -> float:
        u1 = max(1e-4, rng.random())
        u2 = rng.random()
        return math.sqrt(-2.0 * math.log(u1)) * math.cos(math.tau * u2)

    # ------------------------------------------------------------------
    # 2. WALL GENETIC ALGORITHM
    # ------------------------------------------------------------------
    @staticmethod
    def get_active_wall_genome(level_mem: dict[str, Any]) -> dict[str, Any]:
        pop: list[dict[str, Any]] = level_mem["wall_pop"]
        idx = clampi(int(level_mem.get("active_wall_idx", 0)), 0, len(pop) - 1)
        return pop[idx]

    @classmethod
    def record_wall_fitness_and_evolve(
        cls,
        level_mem: dict[str, Any],
        fitness_delta: float,
        rng: random.Random | None = None,
    ) -> None:
        r = rng or random
        pop: list[dict[str, Any]] = level_mem["wall_pop"]
        idx = clampi(int(level_mem.get("active_wall_idx", 0)), 0, len(pop) - 1)
        pop[idx]["fitness"] = clamp(float(pop[idx]["fitness"]) * 0.65 + fitness_delta, 0.05, 5.0)
        level_mem["wall_best_fitness"] = max(
            float(level_mem.get("wall_best_fitness", 0.5)),
            float(pop[idx]["fitness"]),
        )
        next_idx = idx + 1
        if next_idx >= len(pop):
            cls._evolve_wall_population(level_mem, r)
            level_mem["active_wall_idx"] = 0
        else:
            level_mem["active_wall_idx"] = next_idx

    @staticmethod
    def _evolve_wall_population(level_mem: dict[str, Any], rng: random.Random) -> None:
        pop: list[dict[str, Any]] = level_mem["wall_pop"]
        pop.sort(key=lambda g: float(g["fitness"]), reverse=True)
        level_mem["wall_best_fitness"] = float(pop[0]["fitness"])
        level_mem["wall_gen"] = int(level_mem.get("wall_gen", 1)) + 1

        next_pop: list[dict[str, Any]] = [dict(pop[0]), dict(pop[1])]
        while len(next_pop) < len(pop):
            p1 = pop[rng.randrange(min(3, len(pop)))]
            p2 = pop[rng.randrange(min(4, len(pop)))]
            child = {
                "range_mult": clamp(
                    (float(p1["range_mult"]) if rng.random() < 0.5 else float(p2["range_mult"]))
                    + rng.uniform(-0.08, 0.08),
                    0.78,
                    1.28,
                ),
                "telegraph_scale": clamp(
                    (float(p1["telegraph_scale"]) if rng.random() < 0.5 else float(p2["telegraph_scale"]))
                    + rng.uniform(-0.05, 0.05),
                    0.84,
                    1.15,
                ),
                "combo_weight": clamp(
                    (float(p1["combo_weight"]) if rng.random() < 0.5 else float(p2["combo_weight"]))
                    + rng.uniform(-0.18, 0.18),
                    0.3,
                    1.8,
                ),
                "lead_time": clamp(
                    (float(p1["lead_time"]) if rng.random() < 0.5 else float(p2["lead_time"]))
                    + rng.uniform(-0.04, 0.04),
                    0.06,
                    0.30,
                ),
                "fitness": 0.5 * (float(p1["fitness"]) + float(p2["fitness"])),
            }
            next_pop.append(child)
        level_mem["wall_pop"] = next_pop

    # ------------------------------------------------------------------
    # 3. MOVING PLATFORM — FUZZY LOGIC CONTROLLER
    # ------------------------------------------------------------------
    @staticmethod
    def evaluate_platform_fuzzy(
        plat_pos: Vec2,
        plat_home: Vec2,
        patrol_range: Vec2,
        predictor: PlayerPredictor,
        player_pos: Vec2,
    ) -> dict[str, Any]:
        pred_land = predictor.predicted_landing
        dx_land = pred_land.x - plat_pos.x
        dist_land = plat_pos.distance_to(pred_land)
        dist_now = plat_pos.distance_to(player_pos)

        mu_land_close = clamp(1.0 - dist_land / 150.0, 0.0, 1.0)
        mu_airborne = 1.0 if predictor.is_jump_committed else (0.35 if predictor.is_airborne else 0.0)
        on_top = abs(player_pos.x - plat_pos.x) < 52.0 and 8.0 < (plat_pos.y - player_pos.y) < 58.0
        mu_player_near = clamp(1.0 - dist_now / 260.0, 0.0, 1.0)

        if on_top:
            return {"mode": "CARRY", "target_offset": Vec2(0.0, 0.0), "disrupt_strength": 0.0}

        disrupt_rule = min(mu_land_close, mu_airborne)
        bait_rule = min(mu_player_near, 1.0 - mu_airborne) * 0.55

        if disrupt_rule > 0.32:
            dodge_dir = -1.0 if dx_land >= 0.0 else 1.0
            shift_x = clamp(
                dodge_dir * patrol_range.x * (0.55 + 0.45 * disrupt_rule),
                -patrol_range.x,
                patrol_range.x,
            )
            shift_y = clamp(patrol_range.y * 0.45 * disrupt_rule, -patrol_range.y, patrol_range.y)
            return {
                "mode": "DISRUPT-SLIDE",
                "target_offset": Vec2(shift_x, shift_y),
                "disrupt_strength": disrupt_rule,
            }
        if bait_rule > 0.28:
            lure_dir = signf(player_pos.x - plat_home.x)
            shift_x = clamp(lure_dir * patrol_range.x * 0.45 * bait_rule, -patrol_range.x, patrol_range.x)
            return {
                "mode": "LURE-DRIFT",
                "target_offset": Vec2(shift_x, 0.0),
                "disrupt_strength": bait_rule,
            }

        return {"mode": "PATROL", "target_offset": Vec2(0.0, 0.0), "disrupt_strength": 0.0}

    # ------------------------------------------------------------------
    # 4. STAIR MANIPULATORS — MONTE CARLO TREE SEARCH (UCB1)
    # ------------------------------------------------------------------
    @classmethod
    def mcts_select_stair_config(
        cls,
        stair_pos: Vec2,
        current_config_id: int,
        predictor: PlayerPredictor,
        iterations: int = 24,
        rng: random.Random | None = None,
    ) -> dict[str, Any]:
        r = rng or random
        n_actions = len(cls.STAIR_CONFIGS)
        visits = [0] * n_actions
        rewards = [0.0] * n_actions
        total_visits = 0
        pred_future = predictor.predicted_pos_at(0.32)

        for _ in range(iterations):
            chosen = 0
            best_ucb = -1e9
            for a in range(n_actions):
                if visits[a] == 0:
                    chosen = a
                    break
                avg = rewards[a] / float(visits[a])
                ucb = avg + 1.15 * math.sqrt(math.log(float(total_visits)) / float(visits[a]))
                if ucb > best_ucb:
                    best_ucb = ucb
                    chosen = a

            cfg = cls.STAIR_CONFIGS[chosen]
            score = cls._rollout_stair_disruption(stair_pos, cfg["steps"], pred_future, predictor.est_vel)
            if chosen == current_config_id:
                score -= 0.18
            score += r.uniform(-0.08, 0.08)

            visits[chosen] += 1
            rewards[chosen] += score
            total_visits += 1

        best_id = 0
        best_val = -1e9
        for a in range(n_actions):
            if visits[a] > 0:
                mean_r = rewards[a] / float(visits[a])
                if mean_r > best_val:
                    best_val = mean_r
                    best_id = a

        return {
            "config_id": best_id,
            "config": cls.STAIR_CONFIGS[best_id],
            "score": best_val,
            "rollouts": iterations,
        }

    @staticmethod
    def _rollout_stair_disruption(
        stair_pos: Vec2,
        steps: list[dict[str, Any]],
        pred_pos: Vec2,
        pred_vel: Vec2,
    ) -> float:
        score = 0.25
        local_anchors = [Vec2(-44.0, 24.0), Vec2(0.0, 0.0), Vec2(44.0, -24.0)]
        for i in range(min(3, len(steps))):
            st = steps[i]
            off: Vec2 = st["offset"]
            world_step = stair_pos + local_anchors[i] + off
            dist = world_step.distance_to(pred_pos)
            if not bool(st["active"]):
                if dist < 95.0:
                    score += 0.65 * (1.0 - dist / 95.0)
            else:
                if dist < 110.0 and off.length() > 4.0:
                    score += 0.35 * (1.0 - dist / 110.0)
        if signf(pred_vel.x) == signf(stair_pos.x - pred_pos.x) and abs(pred_vel.x) > 40.0:
            score += 0.15
        return clamp(score, 0.0, 1.4)
