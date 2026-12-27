"""Distributed trap policies and a small, deterministic auction for activation slots."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Any

from ..config import COLS, TILE_SIZE
from ..math_utils import Vec2
from .opponent import Opponent

KINDS = ("hole", "spike", "wall")
TACTICS = ("direct", "bait", "assist")


def clean_team(raw: Any) -> dict[str, Any]:
    """Bound both the memory footprint and the influence of old observations."""
    data = raw if isinstance(raw, dict) else {}

    def counter(value: Any) -> int:
        return min(10000, max(0, value)) if type(value) is int else 0

    memory: dict[str, Any] = {key: counter(data.get(key)) for key in ("jumps", "dashes", "landings")}
    cells = data.get("cells")
    memory["cells"] = [counter(n) for n in cells] if isinstance(cells, list) and len(cells) == COLS else (
        [0] * COLS
    )
    for kind in KINDS:
        stats = data.get(kind)
        memory[kind] = {}
        for tactic in TACTICS:
            values = stats.get(tactic) if isinstance(stats, dict) else None
            if not isinstance(values, list) or len(values) != 2:
                values = [0, 0]
            uses, points = map(counter, values)
            memory[kind][tactic] = [uses, min(2 * uses, points)]
    return memory


@dataclass(frozen=True)
class Signal:
    sender: str
    group: str
    position: Vec2
    time: float
    tactic: str


@dataclass(frozen=True)
class Observation:
    now: float
    player: Vec2
    velocity: Vec2
    predicted: Vec2
    landing: Vec2 | None
    airborne: bool
    profile: int
    air_bias: float
    combo_weight: float


@dataclass(frozen=True)
class Bid:
    kind: str
    trap: Any
    tactic: str
    utility: float
    reason: str
    partner: Signal | None = None

    @property
    def warning(self) -> float:
        return max(0.20, self.trap.telegraph_time) + (0.10 if self.tactic == "bait" else 0.0)


class Policy:
    kind: str
    ready: str

    def __init__(self, memory: dict[str, Any]) -> None:
        self.stats = memory[self.kind]
        self.shared = memory

    def placement(self, pos: Vec2, obs: Observation) -> tuple[float, str]:
        raise NotImplementedError

    def learned(self, tactic: str) -> float:
        uses, points = self.stats[tactic]
        return (points + 2) / (2 * uses + 4)

    def evaluate(self, trap: Any, obs: Observation) -> tuple[float, str] | None:
        raise NotImplementedError

    def propose(
        self, traps: list[Any], obs: Observation, signal: Signal | None, opponent: Opponent | None = None
    ) -> Bid | None:
        options = []
        for trap in traps:
            if not trap.visible or trap.role == "button" or trap.state != self.ready:
                continue
            partner = None
            if signal and signal.sender != self.kind and 0.22 <= obs.now - signal.time <= 1.25:
                distance = trap.position.distance_to(signal.position)
                if 65 <= distance <= 270 and signal.group == trap.group_id and signal.group not in (
                    "", "default", "unused"
                ):
                    partner = signal
            if trap.role == "followup" and partner is None:
                continue
            result = self.evaluate(trap, obs)
            if result is None:
                continue
            score, reason = result
            if partner:
                tactic = "assist"
                score += 0.16 * (obs.combo_weight if self.kind == "wall" else 1)
                reason = f"Support {partner.sender}"
            elif trap.role == "decoy":
                tactic, reason = "bait", "Delayed warning"
            else:
                tactic = "direct"
            # Smoothed utility from recent outcomes. One assist is worth half a direct hit.
            utility = min(1.0, 0.78 * score + 0.22 * self.learned(tactic))
            if opponent:
                utility = min(1.0, utility + opponent.bonus(self.kind, tactic, partner, obs, trap.position))
            options.append(Bid(self.kind, trap, tactic, utility, reason, partner))
        return max(options, key=lambda b: b.utility, default=None)


class HolePolicy(Policy):
    kind, ready = "hole", "SOLID"

    def placement(self, pos: Vec2, obs: Observation) -> tuple[float, str]:
        col = int(pos.x // TILE_SIZE)
        visits = sum(self.shared["cells"][max(0, col - 1):col + 2])
        if visits:
            return min(0.3, visits * 0.1), "Target past landing"
        return (0.13 if not obs.airborne else 0.0), "Break ground route"

    def evaluate(self, trap: Any, obs: Observation) -> tuple[float, str] | None:
        if trap.trigger_on_step and obs.profile != 0 and trap.role != "followup":
            return None
        dx = abs(obs.predicted.x - trap.position.x)
        if dx > trap.trigger_range or abs(obs.player.y - trap.position.y) > 90:
            return None
        column = int(trap.position.x // TILE_SIZE)
        visits = sum(self.shared["cells"][max(0, column - 1):column + 2])
        habit = min(1.0, visits / 3)
        score = 0.74 - 0.30 * dx / max(1, trap.trigger_range) + 0.24 * habit
        return score, "Frequent landing" if visits >= 3 else "Break approach"


class SpikePolicy(Policy):
    kind, ready = "spike", "RETRACTED"

    def placement(self, pos: Vec2, obs: Observation) -> tuple[float, str]:
        if obs.landing and pos.distance_to(obs.landing) < 80:
            return 0.30, "Cover landing"
        return (0.12 if obs.airborne else 0.06), "Cover route"

    def evaluate(self, trap: Any, obs: Observation) -> tuple[float, str] | None:
        if trap.always_extended:
            return None
        reach = trap.trigger_range
        if obs.air_bias > 0.5 and obs.airborne:
            reach *= 1.15
        if obs.profile == 1 and trap.role == "decoy":
            reach *= 0.72
        dx = abs(obs.predicted.x - trap.position.x)
        if dx > reach or abs(obs.predicted.y - trap.position.y) > 118:
            return None
        intercept = obs.landing is not None and obs.landing.distance_to(trap.position) < 65
        score = 0.78 - 0.32 * dx / max(1, reach)
        if intercept:
            return score + 0.18 + 0.04 * min(self.shared["jumps"] / 5, 1), "Intercept landing"
        return score, "Intercept route"


class WallPolicy(Policy):
    kind, ready = "wall", "IDLE"

    def placement(self, pos: Vec2, obs: Observation) -> tuple[float, str]:
        if abs(obs.velocity.x) > 250:
            return 0.15 + 0.10 * min(1, self.shared["dashes"] / 4), "Slow fast approach"
        return 0.04, "Block route"

    def evaluate(self, trap: Any, obs: Observation) -> tuple[float, str] | None:
        distance = obs.predicted.distance_to(trap.position)
        reach = trap.trigger_range * (0.78 if obs.profile == 2 else 1)
        if distance > reach:
            return None
        approaching = (trap.position.x - obs.player.x) * obs.velocity.x > 0
        score = 0.70 - 0.30 * distance / max(1, reach)
        if approaching:
            return score + 0.12 + 0.10 * min(1, self.shared["dashes"] / 4), "Block approach"
        return score, "Restrict retreat"


class TrapTeam:
    """The team owns bids and memory. Only the director may actuate a trap."""

    def __init__(self, memory: dict[str, Any]) -> None:
        self.events: deque[tuple[float, str, str]] = deque(maxlen=6)
        self.begin_attempt(memory)

    def begin_attempt(self, memory: dict[str, Any]) -> None:
        self.memory = memory
        self.opponent: Opponent | None = None
        self.policies = [HolePolicy(memory), SpikePolicy(memory), WallPolicy(memory)]
        self.next_vote = 0.0
        self.recent: deque[Signal] = deque(maxlen=2)
        self.actions: deque[tuple[Signal, Any, Signal | None]] = deque(maxlen=16)
        self.placement_bids: list[tuple[str, str, float]] = []
        self.placed = ""
        self.last_placement = ""
        self.bids: list[Bid] = []
        self.winner = ""
        self.last_veto = ""

    def observe(self, event: str, pos: Vec2) -> None:
        self.memory[event] = min(10000, self.memory[event] + 1)
        if event == "landings":
            col = max(0, min(COLS - 1, int(pos.x // TILE_SIZE)))
            cells = self.memory["cells"]
            cells[col] = min(10000, cells[col] + 1)

    def rank_sites(
        self, obs: Observation, sites: dict[str, list[tuple[float, dict[str, Any]]]]
    ) -> list[tuple[str, dict[str, Any]]]:
        """Each policy offers one site. Geometry and A* remain the referee's responsibility."""
        ranked = []
        for policy in self.policies:
            offers = []
            for base, site in sites.get(policy.kind, ()):
                bonus, reason = policy.placement(site["pos"], obs)
                recent = self.last_placement == policy.kind
                score = base + bonus + 0.18 * policy.learned("direct") - 0.15 * recent
                offers.append((max(0.0, min(1.0, score)), reason, site))
            if offers:
                score, reason, site = max(offers, key=lambda item: item[0])
                ranked.append((score, policy.kind, reason, site))
        ranked.sort(key=lambda item: item[0], reverse=True)
        if ranked:
            self.placed = ""
            self.placement_bids = [(kind, reason, round(score, 3)) for score, kind, reason, _ in ranked]
        return [(kind, site) for _, kind, _, site in ranked]

    def placed_at(self, now: float, kind: str, pos: Vec2) -> None:
        self.placed = self.last_placement = kind
        self.events.append((now, kind, f"Placed at x={pos.x:.0f}"))

    def decide(
        self, obs: dict[str, Observation], traps: dict[str, list[Any]], verified: bool
    ) -> Bid | None:
        now = obs["hole"].now
        if now < self.next_vote:
            return None
        self.next_vote = now + 0.05
        last = self.recent[-1] if self.recent else None
        proposals = [p.propose(traps[p.kind], obs[p.kind], last, self.opponent) for p in self.policies]
        bids = [b for b in proposals if b is not None]
        if not bids:
            return None
        self.bids = bids
        self.winner = ""
        veto = ""
        if not verified:
            veto = "No verified route"
        elif len(self.recent) == 2 and now - self.recent[0].time < 0.65:
            veto = "Two attacks in 650 ms"
        elif last and now - last.time < 0.35:
            # Avoid overlapping warnings at the same location.
            bids = [b for b in bids if b.trap.position.distance_to(last.position) >= 65]
            if not bids:
                veto = "Overlapping warnings"
        if veto:
            if veto != self.last_veto:
                self.events.append((now, "gate", veto))
            self.last_veto = veto
            return None
        self.last_veto = ""
        return max(bids, key=lambda b: b.utility)

    def commit(self, now: float, bid: Bid) -> None:
        signal = Signal(bid.kind, bid.trap.group_id, bid.trap.position, now, bid.tactic)
        if self.opponent:
            self.opponent.warning(bid.kind, now)
        self.recent.append(signal)
        self.actions.append((signal, bid.trap, bid.partner))
        self.next_vote = now + 0.23
        self.winner = bid.kind
        self.events.append((now, bid.kind, f"{bid.reason} at x={signal.position.x:.0f}"))
        stats = self.memory[bid.kind][bid.tactic]
        if stats[0] >= 32:
            stats[:] = [v // 2 for v in stats]
        stats[0] += 1

    def finish(self, now: float, source: Any = None) -> bool:
        """Credit only a recent matching activation and its explicit teammate."""
        credited = False
        for signal, trap, partner in reversed(self.actions):
            if now - signal.time > 3.0:
                break
            if trap is not source or trap.group_id != signal.group:
                continue
            if getattr(trap, "home_position", trap.position) != signal.position:
                continue
            credited = True
            self.memory[signal.sender][signal.tactic][1] += 2
            self.events.append((now, signal.sender, "Direct hit"))
            if partner:
                self.memory[partner.sender][partner.tactic][1] += 1
                self.events.append((now, partner.sender, "Assist credited"))
            break
        self.actions.clear()
        return credited

    def snapshot(self) -> dict[str, Any]:
        return {
            "sites": tuple(self.placement_bids),
            "placed": self.placed,
            "profile": tuple(self.memory[k] for k in ("jumps", "dashes", "landings")),
            "bids": tuple((b.kind, b.reason, round(b.utility, 3)) for b in self.bids),
            "winner": self.winner,
            "events": tuple(self.events),
        }
