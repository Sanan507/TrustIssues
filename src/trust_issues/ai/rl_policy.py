"""Standalone feed-forward policy. No route, teacher weights or simulated actions."""

import json
from pathlib import Path

from .neural import ACTIONS, forward, observe
from .vision import correction, scan

MODEL_DIR = Path(__file__).with_name("policies")
PERIOD = 8


class RLPolicy:
    def __init__(
        self, weights, *, trace=None, mirror=False, period=PERIOD, reactive=False, ground_period=None
    ):
        self.mirror = mirror
        self.period = period
        self.ground_period = ground_period or period
        self.reactive = reactive
        self.trace = trace
        self.weights = weights
        self.reset()

    @classmethod
    def load(cls, level, directory=MODEL_DIR):
        path = directory / f"stage{level}.json"
        record = json.loads(path.read_text())
        if record["level"] != level:
            raise ValueError(f"Wrong stage checkpoint in {path}")
        if record.get("algorithm") == "skill_bandit":
            from .climber import Climber

            return Climber(record)
        return cls(record["weights"], **record.get("controls", {}))

    def reset(self):
        self.left = 0
        self.landing = None
        self.status_text = "RL policy"
        self.alerts = None
        self.was_grounded = False

    def compute_controls(
        self, player, dt, cells, spikes, floors, walls, goals, platforms, stairs, *, solids, portal
    ):
        if self.landing is None or player.on_floor:
            self.landing = max(0, min(17, round(player.position.y / 40)))
        alerts = (
            player.gravity_dir,
            tuple(
                (i, t.state)
                for i, t in enumerate((*spikes, *floors, *walls))
                if t.visible and t.state in ("TELEGRAPH", "EXTENDED", "OPEN", "MOVING")
            ),
        )
        jump = dash = False
        transition = self.reactive and player.on_floor != self.was_grounded
        self.was_grounded = player.on_floor
        if self.left == 0 or alerts != self.alerts or transition:
            self.alerts = alerts
            direction = 1 if portal.center.x >= player.position.x else -1
            if len(self.weights) >= 3 and self.weights[2]:
                direction = 1 if portal.center.x >= player.spawn_position.x else -1
            features = observe(player, solids, spikes, portal, mirror=self.mirror)
            features[0] *= direction
            features[2] *= direction
            if len(self.weights) == 6:
                features.extend(scan(player, solids, spikes, features, direction))
                if self.mirror:
                    # The scan already uses action coordinates. Only world-frame
                    # alerts and the absolute facing flag still need reflection.
                    for i in (30, 34, -2):
                        features[i] *= -1
            inputs = (
                features,
                self.landing,
                not player.on_floor and player._coyote_timer <= dt,
                player._dash_cooldown_timer > dt or player._dash_timer > 0,
            )
            action = self.decide(*inputs)
            if self.trace is not None:
                self.trace.append((inputs, action))
            move, jump, dash = ACTIONS[action]
            self.move = move * direction
            self.left = self.ground_period if player.on_floor else self.period
            self.status_text = "RL " + ("Dash" if dash else "Jump" if jump else "Move" if move else "Wait")
        self.left -= 1
        return dict(move=self.move, jump_pressed=jump, jump_released=False, dash_pressed=dash)

    def scores(self, features, landing, jump_blocked, dash_blocked):
        _, logits = forward(self.weights, features)
        if len(self.weights) >= 3 and self.weights[2]:
            bias = self.weights[2][landing]
            logits = [z + b for z, b in zip(logits, bias)]
        if len(self.weights) == 6:
            delta = correction(self.weights, features[38:])
            logits = [z + adjustment for z, adjustment in zip(logits, delta)]
        if jump_blocked:
            logits[3:5] = [-float("inf")] * 2
        if dash_blocked:
            logits[5:7] = [-float("inf")] * 2
        return logits

    def decide(self, features, landing, jump_blocked, dash_blocked):
        logits = self.scores(features, landing, jump_blocked, dash_blocked)
        return max(range(len(logits)), key=logits.__getitem__)
