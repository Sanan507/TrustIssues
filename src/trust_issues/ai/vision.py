"""A residual controller for new observations. Older checkpoints remain playable."""

import math
import operator

from .neural import forward

OFFSETS = (-240, -180, -120, -80, -40, 0, 40, 80, 120, 180, 240)
HEIGHTS = (8, -28, -92, -132)
INPUTS = 8 + len(OFFSETS) * len(HEIGHTS) + 8 + 6 + 1


def scan(player, solids, spikes, base, direction):
    """Use the action coordinate frame, including when moving back toward spawn."""
    p = player.position
    g = player.gravity_dir
    features = base[:8]
    for dx in OFFSETS:
        x = p.x + direction * dx
        column = [r for r, _ in solids if r.left <= x < r.right]
        for dy in HEIGHTS:
            y = p.y - 23 + g * (dy + 23)
            features.append(float(any(r.top <= y < r.bottom for r in column)))
    alerts = base[29:37]
    for index in (1, 5):
        alerts[index] *= direction
        alerts[index + 1] *= g
    features.extend(alerts)
    # Keep hazards on both sides. An irrelevant nearest spike can be behind the player.
    nearby = []
    for spike in spikes:
        if not spike.visible or spike.state not in ("TELEGRAPH", "EXTENDED"):
            continue
        rect = spike.hurt_rect
        distance = (rect.center.x - p.x) * direction
        if abs(rect.center.y - (p.y - 23)) < 65 and abs(distance) <= 320:
            nearby.append((distance, rect.w / 2, float(spike.is_lethal)))
    for side in (1, -1):
        candidates = [
            (max(0, x * side - width), lethal) for x, width, lethal in nearby if x * side + width >= 0
        ]
        distance, lethal = min(candidates, default=(320, 0))
        features.extend([float(bool(candidates)), 1 - distance / 320, lethal])
    return features + [float(direction), 1.0]


def expand(weights, rng):
    """Start with a zero correction so the first rollout preserves the parent."""
    if len(weights) == 6:
        return weights

    def matrix(rows, cols):
        return [[rng.gauss(0, 1.5 / math.sqrt(cols)) for _ in range(cols)] for _ in range(rows)]

    memory = weights[2] if len(weights) == 3 else []
    return [*weights[:2], memory, matrix(32, INPUTS + 1), matrix(16, 33), [[0.0] * 17 for _ in range(7)]]


def embedding(weights, features):
    if len(features) != INPUTS + 1:
        raise ValueError("Invalid expanded observation width")
    _, middle = forward(weights[3:5], features)
    return [math.tanh(value) for value in middle] + [1.0]


def correction(weights, features):
    state = embedding(weights, features)
    return [sum(map(operator.mul, row, state)) for row in weights[5]]
