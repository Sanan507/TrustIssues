"""Base interface for all adaptive environmental agents."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ai2dgame.engine.models import ActionProposal, WorldEvent, WorldState


class AdaptiveAgent(ABC):
    """Abstract base class for an environmental adversary agent."""

    name: str

    @abstractmethod
    def propose(self, world: WorldState, dt: float) -> list[ActionProposal]:
        """Inspect world state and return candidate environmental mutations."""

    def on_events(self, world: WorldState, events: list[WorldEvent]) -> None:  # noqa: B027
        """Optional hook called after each physics tick with emitted world events."""

    def on_attempt_end(self, world: WorldState) -> None:  # noqa: B027
        """Optional hook called when a player dies, resets, or finishes a level."""
