"""Shared game session orchestrating agents, fairness arbitration, physics, and hooks."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ai2dgame.agents import (
    AdaptiveAgent,
    GeneticWallAgent,
    KalmanFuzzyPlatformAgent,
    MCTSStairAgent,
    ThompsonSamplingSpikeAgent,
    WallGene,
)
from ai2dgame.coordinator import FairnessCoordinator
from ai2dgame.engine import (
    PlayerInput,
    WorldEvent,
    WorldState,
    load_level,
    reset_player_to_spawn,
    step_world,
)


def build_default_agents() -> tuple[AdaptiveAgent, ...]:
    """Instantiate the standard 4-agent adversarial ensemble."""
    return (
        GeneticWallAgent(
            genome=[
                WallGene(wall_id="wall_slam_1", trigger_distance_x=95.0, offset_x=0.0, offset_y=85.0),
                WallGene(wall_id="wall_slam_2", trigger_distance_x=95.0, offset_x=0.0, offset_y=80.0),
            ]
        ),
        ThompsonSamplingSpikeAgent(),
        KalmanFuzzyPlatformAgent(),
        MCTSStairAgent(),
    )


@dataclass
class GameSession:
    """Unified simulation loop shared by interactive play, bots, GA training, and tests."""

    world: WorldState
    agents: tuple[AdaptiveAgent, ...] = field(default_factory=build_default_agents)
    coordinator: FairnessCoordinator = field(default_factory=FairnessCoordinator)

    @property
    def predicted_pos(self) -> tuple[float, float] | None:
        """Expose latest trajectory prediction for the debug HUD if available."""
        for agent in self.agents:
            if isinstance(agent, KalmanFuzzyPlatformAgent):
                return agent.last_prediction
        return None

    def step(self, player_input: PlayerInput, dt: float) -> list[WorldEvent]:
        """Advance one simulation tick through agents -> coordinator -> physics -> hooks."""
        was_alive = self.world.player.alive
        was_goal = self.world.player.reached_goal
        self.world.events.clear()

        if self.world.player.alive and not self.world.player.reached_goal:
            proposals = []
            for agent in self.agents:
                proposals.extend(agent.propose(self.world, dt))
            self.coordinator.arbitrate_and_apply(self.world, proposals)

        coordinator_events = list(self.world.events)
        step_world(self.world, player_input, dt)
        tick_events = coordinator_events + self.world.events
        self.world.events = tick_events

        for agent in self.agents:
            agent.on_events(self.world, tick_events)

        attempt_ended = (
            (was_alive and not self.world.player.alive)
            or (not was_goal and self.world.player.reached_goal)
        )
        if attempt_ended:
            for agent in self.agents:
                agent.on_attempt_end(self.world)

        return tick_events

    def reset_attempt(self) -> None:
        """Respawn player at active checkpoint and notify agents."""
        reset_player_to_spawn(self.world)
        for agent in self.agents:
            agent.on_attempt_end(self.world)

    def load_level_file(self, level_path: Path) -> None:
        """Replace active world with a freshly loaded level and reset agents."""
        self.world = load_level(level_path)
        for agent in self.agents:
            agent.on_attempt_end(self.world)
