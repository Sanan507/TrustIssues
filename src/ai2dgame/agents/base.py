"""Base interface for all adaptive environmental agents."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ai2dgame.engine.models import ActionProposal, WorldState


class AdaptiveAgent(ABC):
    """Abstract base class for an environmental adversary agent."""

    name: str

    @abstractmethod
    def propose(self, world: WorldState, dt: float) -> list[ActionProposal]:
        """Inspect world state and return candidate environmental mutations."""
