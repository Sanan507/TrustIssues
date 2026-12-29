"""Contextual bandit over neural skills and short feedback maneuvers."""

import math

from .rl_policy import RLPolicy


def region(solids):
    """Use visible stair height and the return landing, before anything moves."""
    if any(type(o).__name__ == "TrapStairs" and r.y >= 490 for r, o in solids):
        return "low_stairs"
    if any(
        type(o).__name__ == "TrapPlatform" and r.y == 360 and r.right >= 230 and r.x < 300 for r, o in solids
    ):
        return "long_landing"
    return "other"


def context(solids, spikes):
    # Use only currently visible geometry, never the generator seed or the trap plan.
    return str(
        tuple(
            sorted((type(o).__name__, int(r.x // 160), int(r.y // 120)) for r, o in solids if o is not None)
        )
    )


def choose(stats, section, layout, n, rng=None):
    local = stats.get(f"{section}:{layout}", {})
    global_ = stats.get(str(section), {})
    values = []
    for i in range(n):
        count, total = global_.get(str(i), [0, 0])
        hits, reward = local.get(str(i), [0, 0])
        mean = (total + 0.5) / (count + 2)
        value = (reward + 3 * mean) / (hits + 3)
        if rng is not None:
            value += rng.gauss(0, 0.38 / math.sqrt(1 + hits + count / 20))
        values.append(value)
    return max(range(n), key=values.__getitem__)


class Climber:
    def __init__(self, record, rng=None):
        self.record = record
        self.rng = rng
        self.reset()

    def reset(self):
        self.status_text = "Learned climb"
        self.section = -1
        self.events = []
        self.skill = None
        self.mode = 0
        self.layout = None
        self.best = 0
        self.route = None
        self.region = None

    def compute_controls(
        self, player, dt, cells, spikes, floors, walls, goals, platforms, stairs, *, solids, portal
    ):
        if self.route is None:
            self.region = region(solids)
            self.route = (
                self.record.get("routes", {}).get(self.region, "ledge")
                if "climb" in self.record
                else "neural"
            )
        if self.route == "ledge":
            from .ledge import control

            self.status_text = "Feedback climb"
            return control(self, player, dt, spikes, solids, portal)
        sign = 1 if player.spawn_position.x < 640 else -1
        x = player.position.x if sign == 1 else 1280 - player.position.x
        y = player.position.y
        if self.layout is None:
            self.layout = context(solids, spikes)
        section = max(self.section, 0)
        if player.on_floor:
            if y <= 310:
                section = 5
            elif y <= 390:
                section = 4 if x < 715 else 3
            elif y <= 465 and x > 1030:
                section = 2
            elif y <= 540 and x > 845:
                section = 1
            elif y > 565:
                section = 0
        if section != self.section:
            self.section = section
            self.best = max(self.best, section)
            choices = self.record["options"][section]
            i = choose(self.record["stats"], section, self.layout, len(choices), self.rng)
            self.events.append((section, i))
            previous, last_mode = self.skill, self.mode
            name, self.mode = choices[i]
            expert = self.record["experts"][name]
            self.skill = RLPolicy(expert["weights"], **expert["controls"])
            if previous and not last_mode and not self.mode and previous.left:
                # Finish an already committed action before changing networks.
                self.skill.left, self.skill.move = previous.left, previous.move
                self.skill.alerts = previous.alerts
                self.skill.was_grounded = previous.was_grounded
            self.jumped = False
        cmd = self.skill.compute_controls(
            player, dt, cells, spikes, floors, walls, goals, platforms, stairs, solids=solids, portal=portal
        )
        # Optional closed-loop ledge skills. No action sequence is replayed.
        if self.mode and section == 0 and x < 850:
            # Vault the opening floor, then extend a jump near its apex.
            # The bandit selects the takeoff distance for the visible geometry.
            ready = player.on_floor or player._coyote_timer > dt
            takeoff = self.mode if x < 285 else 350 if x < 460 else 505 if x < 620 else 760
            jump = ready and (x >= takeoff or (x > 285 and abs(player.velocity.x) < 5))
            dash = (
                not ready
                and x < 670
                and player.velocity.y >= -120
                and player._dash_cooldown_timer <= dt
                and player._dash_timer <= 0
            )
            return dict(move=sign, jump_pressed=jump, jump_released=False, dash_pressed=dash)
        if self.mode and section in (1, 2, 3, 4):
            direction = 1 if section == 1 else -1
            edge = (0, 1040, 1080, 760, 400)[section]
            distance = (edge - x) * direction
            ready = player.on_floor or player._coyote_timer > dt
            if player.on_floor:
                self.jumped = False
            jump = ready and (distance <= self.mode or abs(player.velocity.x) < 1 and distance < 65)
            self.jumped |= jump
            dash = self.jumped and not ready and section == 3 and player.velocity.y >= -60 and x > 690
            return dict(move=sign * direction, jump_pressed=jump, jump_released=False, dash_pressed=dash)
        return cmd
