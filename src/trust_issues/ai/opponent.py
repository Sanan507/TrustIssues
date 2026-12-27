"""Human-only warning responses and a contextual bandit over verified ambush plans."""

from math import log, sqrt

KINDS = ("hole", "wall", "spike")
STYLES = ("mixed", "jump", "dash", "hold")
WINDOW = 0.70


def clean_opponent(raw):
    """Keep a fixed-size history per level. Never store input traces."""
    raw = raw if isinstance(raw, dict) else {}

    def counts(values, size):
        if not isinstance(values, list) or len(values) != size:
            return [0] * size
        return [max(0, min(64, n)) if type(n) is int else 0 for n in values]

    reactions = {}
    plans = {}
    for kind in KINDS:
        reactions[kind] = counts(raw.get(kind), 3)
    for style in STYLES:
        rows = raw.get(style)
        if not isinstance(rows, list) or len(rows) != 4:
            rows = [None] * 4
        plans[style] = []
        for row in rows:
            trials, hits = counts(row, 2)
            plans[style].append([trials, min(trials, hits)])
    return {**reactions, **plans}


def preference(row):
    total = sum(row)
    if total < 3 or max(row) / total < 0.60:
        return "mixed"
    return STYLES[1 + row.index(max(row))]


class Opponent:
    """One attempt. Discarding the instance cancels any uncommitted observations."""

    def __init__(self, raw):
        self.data = clean_opponent(raw)
        totals = [sum(axis) for axis in zip(*(self.data[k] for k in KINDS))]
        self.style = preference(totals)
        self.pending = None
        self.plan = None
        self.engaged = False

    def choose(self, allowed, tie_break):
        # UCB1 explores untested plans first. The original draw breaks ties.
        rows = self.data[self.style]
        total = sum(n for n, _ in rows)

        def score(index):
            n, hits = rows[index]
            return hits / n + sqrt(2 * log(total) / n) if n else float("inf")

        self.plan = max(allowed, key=lambda i: (score(i), i == tie_break))
        return self.plan

    def _record(self, action):
        kind, _ = self.pending
        row = self.data[kind]
        if sum(row) >= 24:
            row[:] = [v // 2 for v in row]
        row[STYLES.index(action) - 1] += 1
        self.pending = None

    def warning(self, kind, now):
        # An overlapping second warning censors an incomplete observation.
        self.expire(now)
        self.pending = (kind, now)
        self.engaged = True

    def expire(self, now):
        if self.pending and now - self.pending[1] >= WINDOW:
            self._record("hold")

    def respond(self, action, now):
        self.expire(now)
        if self.pending and now - self.pending[1] >= 0.08:
            self._record(action)

    def bonus(self, kind, tactic, partner, obs, position):
        # Change ranking only. The usual geometry, timing and safety gates still apply.
        if tactic == "bait":
            return 0.09 if preference(self.data[kind]) in ("jump", "dash") else 0
        if tactic != "assist" or not partner:
            return 0
        expected = preference(self.data[partner.sender])
        if (
            expected == "jump"
            and kind == "spike"
            and obs.airborne
            and obs.landing is not None
            and obs.landing.distance_to(position) < 65
        ):
            return 0.12
        if (
            expected == "dash"
            and kind == "wall"
            and abs(obs.velocity.x) > 400
            and (position.x - obs.player.x) * obs.velocity.x > 0
        ):
            return 0.12
        return 0

    def finish(self, now, hit, cleared):
        self.expire(now)
        # A fall unrelated to a team activation is not evidence for or against a plan.
        if self.engaged and self.plan is not None and (hit or cleared):
            row = self.data[self.style][self.plan]
            if row[0] >= 32:
                row[:] = [n // 2 for n in row]
            row[0] += 1
            row[1] += int(hit)
        return self.data
