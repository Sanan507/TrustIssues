"""Short-horizon motion search using the same collision and movement code as the player."""

from __future__ import annotations

import heapq
from collections import deque
from copy import copy
from typing import TYPE_CHECKING, Any, NamedTuple

from ..config import COLS, TILE_SIZE
from ..math_utils import RectF, Vec2

if TYPE_CHECKING:
    from ..entities.player import PlayerExplorer


class Step(NamedTuple):
    position: Vec2
    move: int
    jump: bool
    release: bool
    dash: bool


def _forecast_player(player: PlayerExplorer) -> PlayerExplorer:
    """Keep movement timers, but never emit events or edit the real player's trail."""
    sim = copy(player)
    sim.bot_controlled = False
    sim.audio = sim.game_state = None
    sim.on_jump = []
    sim.on_dash = []
    sim.on_land = []
    sim.on_died = []
    sim.afterimages = []
    sim.ground_collider = None
    return sim


def _route_cost(position: Vec2, route: list[Vec2], goal: RectF) -> float:
    # Prefer the nearest section of the verified path, even when the next
    # platform is reached by travelling away from the portal.
    x, y = position.x, position.y - 23
    dest = goal.center
    direct = abs(x - dest.x) + 0.2 * abs(y - dest.y)
    if not route or (direct < 100 and abs(y - dest.y) < 100):
        return direct
    best = float("inf")
    cost = remaining = 0.0
    for point in reversed(route):
        dx, dy = dest.x - point.x, dest.y - point.y
        length = point.distance_to(dest)
        t = max(0.0, min(1.0, ((x - point.x) * dx + (y - point.y) * dy) / max(1, length**2)))
        distance = abs(x - point.x - t * dx) + abs(y - point.y - t * dy)
        if distance < best:
            best = distance
            cost = remaining + (1 - t) * length + 0.22 * distance
        remaining += length
        dest = point
    return cost


class Switchback(NamedTuple):
    """Geometry of a three-floor climb in spawn-relative horizontal coordinates."""

    sign: int
    turn: float
    home: float
    middle: float
    upper: float

    @classmethod
    def from_solids(cls, solids, spawn, goal):
        # A newly appeared stair can change the shortest tile path halfway
        # through a jump. Anchor the two turns to permanent stone instead.
        rows = {}
        for rect, owner in solids:
            if owner is not None or not goal.center.y < rect.y <= spawn.y:
                continue
            if TILE_SIZE <= rect.x < (COLS - 1) * TILE_SIZE:
                rows.setdefault(rect.y, []).append(rect.x + TILE_SIZE / 2)
        lanes = sorted((y for y, xs in rows.items() if len(xs) >= 8), reverse=True)
        if len(lanes) != 3:
            return None
        lower, middle, upper = lanes
        sign = 1 if spawn.x < goal.center.x else -1
        # Use the inside edge of each turning ledge as the takeoff target.
        first = [y for y in rows if middle < y < lower and len(rows[y]) >= 2]
        last = [y for y in rows if upper < y < middle and len(rows[y]) >= 2]
        if len(first) != 2 or len(last) != 1:
            return None
        turn = min(sign * x for x in rows[min(first)])
        home = max(sign * x for x in rows[last[0]])
        return cls(sign, turn, home, middle, upper)

    def cost(self, pos: Vec2, goal: RectF) -> float:
        """Estimate distance left along all remaining runs, including reversals."""
        x, y = pos.x * self.sign, pos.y
        final = abs(goal.center.x * self.sign - self.home)
        back = final + self.turn - self.home
        # Allow airborne transitions near a turning ledge only. A jump
        # under a solid ceiling cannot skip an entire traversal.
        if y <= self.upper + 15 or (y < self.middle - 54 and x < self.home + 100):
            return abs(goal.center.x - pos.x) + 0.4 * abs(y - self.upper)
        if y <= self.middle + 12 or (y < self.middle + 48 and x > self.turn - 160):
            return final + max(x - self.home, 0) + 0.6 * abs(y - self.middle)
        if y <= self.middle + 105 and x >= self.turn - 95:
            return back + abs(x - self.turn) + 0.9 * (y - self.middle)
        return back + 140 + abs(x - self.turn) + 0.48 * (y - self.middle)


class MotionPlanner:
    """Best-first search over nine-frame input sequences, capped for interactive play."""

    ACTION_TICKS = 9
    HORIZON_TICKS = 90
    MAX_EXPANSIONS = 24
    TARGET_PROGRESS = 155.0

    def __init__(self) -> None:
        self.climb: Switchback | None = None
        self.policy = None
        self.last_alerts = ()
        self.steps: deque[Step] = deque()
        self.hazards: list[RectF] = []
        self.gravity = 1
        self.goal: RectF | None = None

    def next_step(
        self,
        player: PlayerExplorer,
        dt: float,
        solids: list[tuple[RectF, Any]],
        hazards: list[RectF],
        goal: RectF,
        route: list[Vec2],
    ) -> Step | None:
        if self.policy is not None:
            # A trap can start warning in the middle of a cached jump.
            alerts = self.policy.alerts(solids)
            if alerts != self.last_alerts:
                self.steps.clear()
                self.last_alerts = alerts
        if self.steps and (
            self.hazards != hazards
            or self.gravity != player.gravity_dir
            or self.goal != goal
            or self.steps[0].position.distance_to(player.position) > 5
        ):
            self.steps.clear()
        if not self.steps:
            self.hazards = hazards
            self.goal = goal
            self.gravity = player.gravity_dir
            self.steps.extend(self._search(player, dt, solids, hazards, goal, route, self.policy, self.climb))
        return self.steps.popleft() if self.steps else None

    @classmethod
    def _search(
        cls,
        player: PlayerExplorer,
        dt: float,
        solids: list[tuple[RectF, Any]],
        hazards: list[RectF],
        goal: RectF,
        route: list[Vec2],
        policy=None,
        climb: Switchback | None = None,
    ) -> list[Step]:
        # Freeze moving surfaces for this short prediction. Replan on drift.
        buckets: dict[tuple[int, int], list[tuple[RectF, None]]] = {}
        for rect, obj in solids:
            if policy is not None and policy.crumbling(obj):
                continue
            for col in range(int((rect.left - 24) // 80), int((rect.right + 24) // 80) + 1):
                for row in range(int((rect.top - 16) // 80), int((rect.bottom + 62) // 80) + 1):
                    buckets.setdefault((col, row), []).append((rect, None))

        # On a one-direction route let the search choose its own landing heights.
        if route and all((b.x - a.x) * (goal.center.x - route[0].x) >= 0 for a, b in zip(route, route[1:])):
            route = []
        start = climb.cost(player.position, goal) if climb else _route_cost(player.position, route, goal)
        frontier: list[tuple[float, int, PlayerExplorer, list[Step]]] = [(start, 0, player, [])]
        seen = set()
        best = start
        answer = []
        serial = 0
        for _ in range(cls.MAX_EXPANSIONS):
            if not frontier:
                break
            _, _, state, path = heapq.heappop(frontier)
            if len(path) >= cls.HORIZON_TICKS:
                continue
            can_jump = state.on_floor or state._coyote_timer > dt
            can_dash = state._dash_cooldown_timer <= dt and state._dash_timer <= 0
            actions = [(1, False, False), (-1, False, False), (0, False, False)]
            if can_jump:
                actions.extend([(1, True, False), (-1, True, False)])
            if can_dash:
                actions.extend([(1, False, True), (-1, False, True)])
            # Use the model as a search preference only. Every candidate still
            # goes through the same collision, hazard and landing checks.
            preferences = policy.preferences(state, solids, goal) if policy else {}
            if preferences:
                actions.sort(key=lambda action: -preferences[action])
            if (
                climb
                and can_jump
                and can_dash
                and any(
                    abs(h.center.x - state.position.x) < 110 and abs(h.bottom - state.position.y) < 8
                    for h in hazards
                )
            ):
                # A two-tick rise followed by a dash fits between floor and ceiling spikes.
                actions.extend([(1, True, True), (-1, True, True)])
            for move, jump, dash in actions:
                sim = _forecast_player(state)
                steps = path.copy()
                for tick in range(cls.ACTION_TICKS):
                    pos = sim.position
                    nearby = buckets.get((int(pos.x // 80), int(pos.y // 80)), [])
                    release = tick == 0 and move == 0 and sim.velocity.y * sim.gravity_dir < -85
                    action = Step(pos, move, jump and tick == 0, release, dash and tick == (2 if jump else 0))
                    steps.append(action)
                    sim.physics_step(dt, *action[1:], nearby)
                    box = sim.aabb
                    if sim.position.y > 680 or sim.position.y < 0 or any(box.intersects(h) for h in hazards):
                        break
                    if box.intersects(goal):
                        return steps
                else:
                    pos, vel = sim.position, sim.velocity
                    # Merge near-identical states while preserving momentum and dash availability.
                    key = (
                        round(pos.x / 20),
                        round(pos.y / 16),
                        round(vel.x / 150),
                        round(vel.y / 140),
                        sim.on_floor,
                        round(sim._dash_cooldown_timer * 3),
                    )
                    if key in seen:
                        continue
                    seen.add(key)
                    cost = climb.cost(pos, goal) if climb else _route_cost(pos, route, goal)
                    if sim.on_floor and cost < best:
                        answer, best = steps, cost
                        if start - best >= cls.TARGET_PROGRESS:
                            return answer
                    serial += 1
                    bonus = preferences.get((move, jump, dash), 0.0) * 35
                    heapq.heappush(frontier, (cost + len(steps) * 1.6 - bonus, serial, sim, steps))
        return answer
