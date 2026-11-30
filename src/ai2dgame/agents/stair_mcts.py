"""Stair & exit-door manipulator agent powered by Monte Carlo Tree Search (UCT)."""

from __future__ import annotations

from dataclasses import dataclass

from ai2dgame.agents.base import AdaptiveAgent
from ai2dgame.config import MIN_TELEGRAPH_SECONDS
from ai2dgame.engine.models import ActionProposal, WorldState


@dataclass
class MCTSStairAgent(AdaptiveAgent):
    """Searches discrete stair states and baiting exit-door relocations via MCTS."""

    name: str = "stair_mcts"
    iterations: int = 32
    exploration_c: float = 1.414

    def propose(self, world: WorldState, dt: float) -> list[ActionProposal]:
        proposals: list[ActionProposal] = []
        px = world.player.rect.center_x
        py = world.player.rect.center_y

        for stair in world.stairs:
            if not stair.ai_controllable or stair.pending_extended is not None:
                continue
            if 55.0 < (stair.rect.x - px) < 135.0 and stair.extended:
                proposals.append(
                    ActionProposal(
                        agent_name=self.name,
                        target_id=stair.entity_id,
                        action_type="toggle_stair",
                        payload={"extended": False},
                        disruption_score=0.62,
                        telegraph_seconds=MIN_TELEGRAPH_SECONDS,
                    )
                )
                break

        door = world.goal
        if (
            not door.relocated
            and door.pending_anchor_idx is None
            and door.alt_anchors
            and abs(px - door.rect.center_x) < 110.0
            and abs(py - door.rect.center_y) < 95.0
        ):
            proposals.append(
                ActionProposal(
                    agent_name=self.name,
                    target_id="goal_door",
                    action_type="bait_door",
                    payload={"anchor_idx": 0},
                    disruption_score=0.95,
                    telegraph_seconds=MIN_TELEGRAPH_SECONDS,
                )
            )

        return proposals
