"""Small CPU policy. Inputs are current physics observations, never future trap plans."""

from __future__ import annotations

import json
import math
import operator
from pathlib import Path

from ..math_utils import RectF

CHECKPOINT = Path(__file__).with_name("runner.json")
ACTIONS = (
    (1, False, False),
    (-1, False, False),
    (0, False, False),
    (1, True, False),
    (-1, True, False),
    (1, False, True),
    (-1, False, True),
)
INTERVAL = 9


def observe(player, solids, spikes, goal, *, mirror=False):
    p, v, g = player.position, player.velocity, player.gravity_dir
    values = [
        (goal.center.x - p.x) / 1000,
        (goal.center.y - p.y + 23) / 500,
        v.x / 680,
        v.y / 770,
        float(player.on_floor),
        g,
        max(0, player._dash_cooldown_timer) / 0.7,
        player._coyote_timer / 0.12,
    ]
    # Three heights distinguish pits, walls, and overhead obstructions.
    for dx in (-40, 0, 40, 80, 120, 180, 240):
        x = p.x - dx if mirror else p.x + dx
        column = [(r, obj) for r, obj in solids if r.left <= x < r.right]
        for dy in (8, -28, -92):
            y = p.y - 23 + g * (dy + 23)
            values.append(float(any(r.top <= y < r.bottom for r, _ in column)))
    for kind in ("spike", "surface"):
        if kind == "spike":
            targets = [
                (s.hurt_rect, float(s.is_lethal))
                for s in spikes
                if s.visible and s.state in ("TELEGRAPH", "EXTENDED")
            ]
        else:
            targets = [
                (r, float(obj.frame_delta.y) / 10 if hasattr(obj, "frame_delta") else 0.0)
                for r, obj in solids
                if obj is not None and getattr(obj, "state", "") in ("TELEGRAPH", "MOVING")
            ]
        nearby = [
            (r.center.x - p.x, r.center.y - p.y, state)
            for r, state in targets
            if abs(r.center.x - p.x) < 320 and abs(r.center.y - p.y) < 220
        ]
        dx, dy, state = min(nearby, key=lambda t: t[0] ** 2 + t[1] ** 2, default=(0, 0, 0))
        values.extend([float(bool(nearby)), dx / 320, dy / 220, state])
    return values + [1.0]


def forward(weights, inputs):
    hidden = [math.tanh(sum(map(operator.mul, row, inputs))) for row in weights[0]] + [1.0]
    scores = [sum(map(operator.mul, row, hidden)) for row in weights[1]]
    return hidden, scores


class NeuralRunner:
    def __init__(self, weights):
        self.weights = weights
        self.spikes = []
        self.reset()

    @classmethod
    def load(cls):
        return cls(json.loads(CHECKPOINT.read_text())["weights"])

    def attach(self, director):
        self.spikes = director.spikes
        director.bot_player.planner.policy = self

    def reset(self):
        self.remaining = 0
        self.move = 0
        self.previous = None

    @staticmethod
    def crumbling(obj):
        return getattr(obj, "state", None) == "TELEGRAPH" and hasattr(obj, "depth_tiles")

    def alerts(self, solids):
        return tuple(
            (id(obj), obj.state) for _, obj in solids if getattr(obj, "state", None) == "TELEGRAPH"
        ) + tuple(
            (id(spike), spike.state)
            for spike in self.spikes
            if spike.visible and spike.state in ("TELEGRAPH", "EXTENDED")
        )

    def preferences(self, player, solids, goal):
        if self.weights is None:
            return {}  # Warning-only control for evaluation.
        _, scores = forward(self.weights, observe(player, solids, self.spikes, goal))
        peak = max(scores)
        exps = [math.exp(z - peak) for z in scores]
        total = sum(exps)
        return {action: value / total for action, value in zip(ACTIONS, exps)}

    def act(self, player, solids, spikes, goal: RectF):
        inputs = observe(player, solids, spikes, goal)
        # Reconsider immediately when a new warning appears or gravity reverses.
        alerts = (inputs[5], inputs[-9], inputs[-6], inputs[-5])
        jump = dash = release = False
        if self.remaining <= 0 or alerts != self.previous:
            _, scores = forward(self.weights, inputs)
            if not player.on_floor and player._coyote_timer <= 0:
                scores[3:5] = [-math.inf, -math.inf]
            if player._dash_cooldown_timer > 0:
                scores[5:7] = [-math.inf, -math.inf]
            self.move, jump, dash = ACTIONS[max(range(len(scores)), key=scores.__getitem__)]
            release = self.move == 0 and player.velocity.y * player.gravity_dir < -85
            self.remaining = INTERVAL
            self.previous = alerts
        self.remaining -= 1
        return dict(move=self.move, jump_pressed=jump, jump_released=release, dash_pressed=dash)
