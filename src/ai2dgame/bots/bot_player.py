"""Automated bot players for GA training, benchmarking, and solvability verification."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from ai2dgame.engine.models import PlayerInput, WorldState


@dataclass
class BotPlayer:
    """Baseline bot controller (extendable with A* trajectory following)."""

    noise_prob: float = 0.0
    rng: random.Random = field(default_factory=random.Random)

    def decide(self, world: WorldState) -> PlayerInput:
        """Return movement and jump inputs steering toward the active exit door."""
        dx = world.goal.rect.center_x - world.player.rect.center_x
        move_dir = 1 if dx > 6.0 else (-1 if dx < -6.0 else 0)
        jump = world.player.on_ground and (
            world.goal.rect.center_y < world.player.rect.center_y - 16.0
            or self.rng.random() < 0.08
        )

        if self.noise_prob > 0.0 and self.rng.random() < self.noise_prob:
            jump = not jump

        return PlayerInput(move_dir=move_dir, jump_pressed=jump, jump_held=jump or world.player.vy < 0)
